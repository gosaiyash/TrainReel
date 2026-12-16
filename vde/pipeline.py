"""The main run: ingest -> split -> score -> CLIP -> dedup -> filter -> manifest.jsonl.

Scores are stored for every clip. `apply_filters` only sets status/reasons, so changing a
threshold never needs a re-run (report item M3).
"""
import json
import time
from pathlib import Path

import numpy as np

from .ingest import ingest
from .score import cheap_scores, motion_score, sample_frames
from .split import split_video
from .util import probe, sha256, write_manifest

DEFAULTS = {"min_sharpness": 30.0, "min_motion": 0.002, "max_motion": 0.25,
            "min_brightness": 0.08, "max_brightness": 0.95,
            "min_aesthetic": 4.5, "min_align": 0.20, "dup_threshold": 0.95,
            "max_sideways": 0.35, "max_text_overlay": 0.003}


def apply_filters(rows: list[dict], t: dict | None = None) -> list[dict]:
    t = {**DEFAULTS, **(t or {})}
    for r in rows:
        reasons = []
        if r["sharpness"] < t["min_sharpness"]: reasons.append("blurry")
        if r["motion"] < t["min_motion"]: reasons.append("static")
        if r["motion"] > t["max_motion"]: reasons.append("too_much_motion")
        if not t["min_brightness"] <= r["brightness"] <= t["max_brightness"]: reasons.append("bad_exposure")
        if r.get("aesthetic") is not None and r["aesthetic"] < t["min_aesthetic"]: reasons.append("low_aesthetic")
        if r.get("dup_of"): reasons.append("duplicate")
        if (r.get("sideways") or 0) > t["max_sideways"]: reasons.append("sideways")
        if (r.get("text_overlay") or 0) > t["max_text_overlay"]: reasons.append("burned_in_text")
        r["reasons"] = reasons
        r["status"] = "drop" if reasons else "keep"
        # Weak caption match is not a drop: a human (or the review UI) decides.
        r["needs_review"] = r.get("align") is not None and r["align"] < t["min_align"]
    return rows


def save_filters(path: Path, thresholds: dict | None) -> None:
    """Record only thresholds that differ from DEFAULTS. Storing every default froze old defaults:
    a manifest made with max_sideways 0.03 kept it after the default became 0.35."""
    path.parent.mkdir(parents=True, exist_ok=True)
    own = {k: v for k, v in (thresholds or {}).items() if DEFAULTS.get(k) != v}
    path.write_text(json.dumps(own, indent=2), encoding="utf-8")


def estimate_raw_needed(rows: list[dict], sources: int, target_clips: int) -> dict:
    """Yield estimator (M2): from what we have so far, how many raw videos give target_clips."""
    kept = sum(1 for r in rows if r["status"] == "keep")
    per_video = kept / sources if sources else 0.0
    return {"sources": sources, "clips": len(rows), "kept": kept,
            "keep_rate": round(kept / len(rows), 3) if rows else 0.0,
            "kept_per_video": round(per_video, 3),
            "raw_videos_needed": int(np.ceil(target_clips / per_video)) if per_video else None}


def caption_for(video: Path, default: str) -> str:
    txt = video.with_suffix(".txt")
    return txt.read_text(encoding="utf-8").strip() if txt.exists() else default


def run(input_dir: Path, out_dir: Path, caption: str = "", use_clip: bool = True,
        thresholds: dict | None = None, timer: dict | None = None) -> list[dict]:
    """timer (optional) gets seconds spent per stage, used by the benchmark."""
    timer = timer if timer is not None else {}
    tick = lambda stage, t0: timer.__setitem__(stage, timer.get(stage, 0) + time.perf_counter() - t0)
    out_dir = Path(out_dir)
    t0 = time.perf_counter(); accepted, rejected = ingest(Path(input_dir)); tick("ingest", t0)

    clip_model = None
    if use_clip:
        t0 = time.perf_counter()
        from .clipmodel import Clip
        clip_model = Clip(); tick("load_clip", t0)

    from .checks import TextDetector, sideways_score
    text_detector = TextDetector()
    rows, embs = [], []
    for src in accepted:
        video = Path(src["path"])
        t0 = time.perf_counter(); clips = split_video(video, out_dir / "clips"); tick("split", t0)
        cap = caption_for(video, caption)
        src_sha = sha256(video)  # provenance: proves which exact file each clip came from
        for c in clips:
            t0 = time.perf_counter()
            frames = sample_frames(c)
            row = {"id": c.stem, "clip": str(c), "source_video": str(video), "source_sha256": src_sha,
                   "license": src["license"], "author": src["author"], "source": src["source"],
                   **probe(c), **cheap_scores(frames), "motion": motion_score(c), "caption": cap,
                   "text_overlay": text_detector.text_overlay(frames[::2]), "sideways": None,
                   "aesthetic": None, "align": None, "dup_of": None, "review": None}
            tick("score", t0)
            if clip_model:
                t0 = time.perf_counter()
                s, e = clip_model.score(frames, cap); row.update(s); embs.append(e)
                row["sideways"] = sideways_score(clip_model, frames[::2]); tick("clip", t0)
            rows.append(row)

    if embs:
        from .clipmodel import find_duplicates
        for i, j in find_duplicates(np.stack(embs), (thresholds or {}).get("dup_threshold", 0.95)).items():
            rows[i]["dup_of"] = rows[j]["id"]
    apply_filters(rows, thresholds)
    save_filters(out_dir / "filters.json", thresholds)
    write_manifest(out_dir / "manifest.jsonl", rows)
    write_manifest(out_dir / "rejected.jsonl", rejected)
    return rows
