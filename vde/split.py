"""Scene split: TransNetV2 finds shots, ffmpeg writes one file per scene piece (report item S1).

Measured with `vde shot-eval` on 20 test videos built from real Commons shots (80 known transitions:
31 cuts, 25 dissolves, 24 fades): PySceneDetect AdaptiveDetector, the old splitter, left 34% of clips
spanning two shots (it found 4% of dissolves) and 22% starting/ending inside a dissolve. TransNetV2's
many-hot output (marks every transition frame) at 0.3, plus a 0.25 s guard next to each detected
transition: 0% and 0%, keeping 86% of shot footage, and faster (31 s vs 41 s, 0.2 GB VRAM).
Without the transnetv2-pytorch package it falls back to PySceneDetect ContentDetector.
"""
from functools import lru_cache
from pathlib import Path

import cv2

from .util import probe, run

TRANSNET_THRESHOLD = 0.3
GUARD = 0.25  # seconds trimmed next to a detected transition, so no clip starts mid-dissolve


@lru_cache(maxsize=1)
def _transnet():
    import torch
    from transnetv2_pytorch import TransNetV2
    model = TransNetV2(device="cuda" if torch.cuda.is_available() else "cpu")
    torch.use_deterministic_algorithms(False)  # TransNetV2 turns this on process-wide; keep CLIP/VLM fast
    return model


def _scenes_transnet(video: Path) -> list[tuple[float, float]]:
    model = _transnet()
    _, _, many_hot = model.predict_video(str(video), quiet=True)
    p = many_hot.cpu().numpy()
    fps, last = probe(video)["fps"], len(p) - 1
    out = []
    for a, b in model.predictions_to_scenes(p, TRANSNET_THRESHOLD):
        s, e = a / fps, (b + 1) / fps
        out.append((s + (GUARD if a > 0 else 0), e - (GUARD if b < last else 0)))
    return out


def _scenes_pyscenedetect(video: Path) -> list[tuple[float, float]]:
    from scenedetect import ContentDetector, detect
    return [(s.seconds, e.seconds) for s, e in detect(str(video), ContentDetector(), start_in_scene=True)]


def find_scenes(video: Path, min_len: float = 1.0) -> list[tuple[float, float]]:
    """Return (start, end) seconds for each shot at least min_len long."""
    try:
        out = _scenes_transnet(video)
    except ImportError:
        out = _scenes_pyscenedetect(video)
    return [(s, e) for s, e in out if e - s >= min_len]


def pieces(start: float, end: float, min_len: float, max_len: float) -> list[tuple[float, float]]:
    """Cut a long scene into back-to-back pieces of max_len; keep a tail only if >= min_len."""
    out, t = [], start
    while end - t >= min_len:
        out.append((t, min(t + max_len, end)))
        t += max_len
    return out


def readable(video: Path) -> bool:
    cap = cv2.VideoCapture(str(video))
    ok = cap.read()[0]
    cap.release()
    return ok


def split_video(video: Path, out_dir: Path, min_len: float = 1.0, max_len: float = 10.0) -> list[Path]:
    """Cut each scene into pieces of at most max_len. Re-encodes so cuts are frame-exact."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if not readable(video):  # e.g. Theora .ogv: OpenCV can't decode it, ffmpeg can
        norm = out_dir / "_normalized" / f"{video.stem}.mp4"
        norm.parent.mkdir(exist_ok=True)
        if not norm.exists():
            run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-an", "-c:v", "libx264",
                 "-crf", "16", "-pix_fmt", "yuv420p", str(norm)])
        video = norm
    clips = []
    for i, (s, e) in enumerate(find_scenes(video, min_len)):
        for j, (start, end) in enumerate(pieces(s, e, min_len, max_len)):
            dst = out_dir / f"{video.stem}_s{i:03d}_{j:02d}.mp4"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(video),
                 "-t", f"{end - start:.3f}", "-an",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(dst)])
            clips.append(dst)
    return clips
