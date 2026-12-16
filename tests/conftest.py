"""Test helpers: build tiny synthetic videos with ffmpeg, so tests need no real footage."""
import json
import subprocess
from pathlib import Path

import pytest


def make_video(path: Path, src: str = "testsrc", seconds: float = 3, fps: int = 30,
               size: str = "320x240", vf: str | None = None) -> Path:
    """src is an ffmpeg lavfi source, e.g. 'testsrc', 'color=c=red'."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sep = ":" if "=" in src else "="
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
           "-i", f"{src}{sep}size={size}:rate={fps}", "-t", str(seconds)]
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return path


def concat(path: Path, parts: list[Path]) -> Path:
    """Join videos back to back (hard cuts between them)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    inputs = sum((["-i", str(p)] for p in parts), [])
    filt = "".join(f"[{i}:v]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1[v]"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", filt, "-map", "[v]",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def license_for(video: Path, lic: str = "CC0-1.0") -> None:
    video.with_name(video.stem + ".license.json").write_text(json.dumps({"license": lic, "author": "Test"}))


@pytest.fixture
def two_scene_video(tmp_path) -> Path:
    a = make_video(tmp_path / "parts" / "a.mp4", "testsrc", 3)
    b = make_video(tmp_path / "parts" / "b.mp4", "mandelbrot", 3)
    return concat(tmp_path / "two_scenes.mp4", [a, b])
