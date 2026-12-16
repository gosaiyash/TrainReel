"""Scene split: PySceneDetect finds cuts, ffmpeg writes one file per scene piece."""
from pathlib import Path

import cv2
from scenedetect import AdaptiveDetector, detect

from .util import run


def find_scenes(video: Path, min_len: float = 1.0) -> list[tuple[float, float]]:
    """Return (start, end) seconds for each scene at least min_len long."""
    scenes = detect(str(video), AdaptiveDetector(), start_in_scene=True)
    out = [(s.seconds, e.seconds) for s, e in scenes]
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
