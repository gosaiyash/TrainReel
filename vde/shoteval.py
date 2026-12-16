"""Shot-detection evaluation (report item S1) without hand labelling.

Builds test videos by joining real single-shot clips with hard cuts, dissolves and fades through
black at known times (ffmpeg xfade), then scores a detector's cut list against them.
A detection counts as a hit if it lands inside a transition (cuts: +-0.25 s; dissolves/fades: the
transition window +-0.25 s). Each transition can be hit once; extra detections are false positives.
"""
import json
import random
from pathlib import Path

from .util import probe, run

TRANSITIONS = ["cut", "dissolve", "fadeblack"]
TOL = 0.25


def make_video(shots: list[Path], out: Path, rng: random.Random, fps: int = 30) -> dict:
    """Join 3-5 s pieces of `shots` with random transitions. Returns ground truth."""
    lens = [round(rng.uniform(3, 5), 2) for _ in shots]
    kinds = [rng.choice(TRANSITIONS) for _ in shots[1:]]
    durs = [1 / fps if k == "cut" else round(rng.uniform(0.5, 1.5), 2) for k in kinds]
    inputs, chains, truth = [], [], []
    for i, (s, ln) in enumerate(zip(shots, lens)):
        inputs += ["-i", str(s)]
        chains.append(f"[{i}:v]trim=0:{ln},setpts=PTS-STARTPTS,scale=1280:720:force_original_aspect_ratio=increase,"
                      f"crop=1280:720,fps={fps},setsar=1,format=yuv420p[v{i}]")
    prev, t = "v0", lens[0]
    for k, (kind, d) in enumerate(zip(kinds, durs), start=1):
        offset = t - d
        name = "fade" if kind == "dissolve" else ("fadeblack" if kind == "fadeblack" else "fade")
        chains.append(f"[{prev}][v{k}]xfade=transition={name}:duration={d}:offset={offset:.3f}[x{k}]")
        truth.append({"kind": kind, "start": round(offset, 3), "end": round(offset + d, 3)})
        prev, t = f"x{k}", offset + lens[k]
    out.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(chains), "-map", f"[{prev}]",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)])
    return {"video": str(out), "transitions": truth, "duration": probe(out)["duration"]}


def make_testset(shot_pool: list[Path], out_dir: Path, n_videos: int = 20, shots_per_video: int = 5,
                 seed: int = 0) -> list[dict]:
    rng = random.Random(seed)
    truth = [make_video(rng.sample(shot_pool, shots_per_video), Path(out_dir) / f"cuts_{i:02d}.mp4", rng)
             for i in range(n_videos)]
    (Path(out_dir) / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    return truth


def score(truth: list[dict], detected: list[list[float]]) -> dict:
    """detected[i] = cut times (s) found in truth[i]['video']. Precision / recall, also per transition kind."""
    hits = {k: [0, 0] for k in TRANSITIONS}   # kind -> [found, total]
    tp = fp = 0
    for t, cuts in zip(truth, detected):
        free = list(t["transitions"])
        for c in sorted(cuts):
            match = next((g for g in free if g["start"] - TOL <= c <= g["end"] + TOL), None)
            if match:
                free.remove(match); tp += 1; hits[match["kind"]][0] += 1
            else:
                fp += 1
        for g in t["transitions"]:
            hits[g["kind"]][1] += 1
    total = sum(v[1] for v in hits.values())
    return {"precision": round(tp / (tp + fp), 3) if tp + fp else 1.0, "recall": round(tp / total, 3),
            "false_cuts": fp, **{f"recall_{k}": round(f / n, 3) if n else None for k, (f, n) in hits.items()}}


def segment_quality(truth: list[dict], segments: list[list[tuple[float, float]]], min_len: float = 1.0) -> dict:
    """What the dataset actually gets. segments[i] = (start, end) s of each clip kept from truth[i].
    montage = clips that span two shots (serious). blended_edge = clips that start or end with more than
    2 frames of a dissolve / fade (milder, but teaches a fake fade). footage_kept = share of clean shot
    time that ends up in some clip."""
    margin = 0.07  # ~2 frames of slack
    clips = montage = blended = 0
    shot_time = kept_time = 0.0
    for t, segs in zip(truth, segments):
        segs = [(float(s), float(e)) for s, e in segs if e - s >= min_len]
        clips += len(segs)
        for s, e in segs:
            gs = t["transitions"]
            if any(s < g["start"] - margin and e > g["end"] + margin for g in gs):
                montage += 1
            elif any(g["kind"] != "cut" and min(e, g["end"]) - max(s, g["start"]) > margin for g in gs):
                blended += 1
        edges = [0.0] + [x for g in t["transitions"] for x in (g["start"], g["end"])] + [t["duration"]]
        for a, b in zip(edges[0::2], edges[1::2]):
            shot_time += b - a
            kept_time += sum(max(0.0, min(b, e) - max(a, s)) for s, e in segs)
    pct = lambda n: round(100 * n / clips, 1) if clips else 0.0
    return {"clips": clips, "montage_pct": pct(montage), "blended_edge_pct": pct(blended),
            "footage_kept_pct": round(100 * kept_time / shot_time, 1) if shot_time else 0.0}


def evaluate_splitter(truth: list[dict]) -> dict:
    """Run the real splitter (vde.split.find_scenes) on every test video and score it."""
    from .split import find_scenes
    segments = [find_scenes(Path(t["video"]), min_len=0.0) for t in truth]
    cuts = [[(a[1] + b[0]) / 2 for a, b in zip(segs, segs[1:])] for segs in segments]
    return {**score(truth, cuts), **segment_quality(truth, segments)}
