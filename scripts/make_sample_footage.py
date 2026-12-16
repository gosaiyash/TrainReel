"""Make synthetic 720p sample footage (OWNED license) for benchmarks and demos.

Usage: python scripts/make_sample_footage.py samples/footage [videos] [scenes_per_video]
Synthetic patterns only, so benchmark speed is real but keep rates are not like real footage.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCES = ["testsrc2", "mandelbrot", "life=mold=10:ratio=0.5", "cellauto=rule=30",
           "smptehdbars", "rgbtestsrc", "testsrc"]


def main(out: Path, videos: int = 6, scenes: int = 3, seconds: int = 8) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    for v in range(videos):
        parts = []
        for s in range(scenes):
            src = SOURCES[(v * scenes + s) % len(SOURCES)]
            sep = ":" if "=" in src else "="
            p = tmp / f"{v}_{s}.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                            f"{src}{sep}size=1280x720:rate=30", "-t", str(seconds),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(p)], check=True)
            parts.append(p)
        inputs = sum((["-i", str(p)] for p in parts), [])
        filt = "".join(f"[{i}:v]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1[v]"
        subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", filt, "-map", "[v]",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out / f"video{v}.mp4")], check=True)
    (out / "licenses.json").write_text(json.dumps({"*": {"license": "OWNED", "author": "synthetic"}}))
    print(f"wrote {videos} videos to {out}")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(Path(a[0] if a else "samples/footage"), *(int(x) for x in a[1:3]))
