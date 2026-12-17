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
from .util import probe, read_manifest, sha256, write_manifest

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
        thresholds: dict | None = None, timer: dict | None = None,
        clip_min: float = 1.0, clip_max: float = 10.0, progress=None) -> list[dict]:
    """timer (optional) gets seconds spent per stage, used by the benchmark.
    clip_min / clip_max: shortest clip kept and longest clip cut (seconds).
    progress (optional): called as progress(done, total, message) once per source video."""
    progress = progress or (lambda *a: None)
    timer = timer if timer is not None else {}
    tick = lambda stage, t0: timer.__setitem__(stage, timer.get(stage, 0) + time.perf_counter() - t0)
    out_dir = Path(out_dir)
    t0 = time.perf_counter(); accepted, rejected = ingest(Path(input_dir)); tick("ingest", t0)

    clip_model = None
    progress(0, len(accepted), "Loading the AI models" if use_clip else "Starting")
    if use_clip:
        t0 = time.perf_counter()
        from .clipmodel import Clip
        clip_model = Clip(); tick("load_clip", t0)

    from .checks import TextDetector, sideways_score
    text_detector = TextDetector()
    rows, embs = [], []
    for k, src in enumerate(accepted):
        video = Path(src["path"])
        progress(k, len(accepted), f"Cutting and checking {video.name}")
        t0 = time.perf_counter(); clips = split_video(video, out_dir / "clips", clip_min, clip_max); tick("split", t0)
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
    progress(len(accepted), len(accepted), "Finding duplicates and applying quality rules")
    apply_filters(rows, thresholds)
    save_filters(out_dir / "filters.json", thresholds)
    write_manifest(out_dir / "manifest.jsonl", rows)
    write_manifest(out_dir / "rejected.jsonl", rejected)
    return rows


def load_filters(manifest: Path) -> dict:
    """The user's own threshold choices for this run (defaults fill the rest in apply_filters)."""
    f = Path(manifest).with_name("filters.json")
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def carry_over(old_rows: list[dict], new_rows: list[dict]) -> int:
    """Keep human work when a run is repeated: review decisions, edited captions and AI captions move to
    the new rows with the same clip id. Returns how many clips kept something."""
    old = {r["id"]: r for r in old_rows}
    kept = 0
    for r in new_rows:
        o = old.get(r["id"])
        if not o:
            continue
        if o.get("review"):
            r["review"] = o["review"]
        if o.get("caption_edited") or o.get("caption_source") == "vlm":
            for k in ("caption", "caption_edited", "caption_source", "caption_hint", "caption_vlm", "align"):
                if k in o:
                    r[k] = o[k]
        kept += bool(o.get("review") or o.get("caption_edited") or o.get("caption_source") == "vlm")
    return kept


def rescore_manifest(path: Path, use_clip: bool = True, progress=None) -> list[dict]:
    """Add the sideways and burned-in-text scores to an existing manifest. Reviews and captions are kept."""
    from .checks import TextDetector, sideways_score
    progress = progress or (lambda *a: None)
    rows = read_manifest(path)
    detector = TextDetector()
    clip_model = None
    if use_clip:
        progress(0, len(rows), "Loading the image model")
        from .clipmodel import Clip
        clip_model = Clip()
    for i, r in enumerate(rows):
        progress(i, len(rows), f"Checking {r['id']}")
        frames = sample_frames(r["clip"], 4)
        r["text_overlay"] = detector.text_overlay(frames)
        r["sideways"] = sideways_score(clip_model, frames) if clip_model else None
    apply_filters(rows, load_filters(path))
    write_manifest(path, rows)
    return rows
