"""Turn the raw demo recording into docs/media/demo.mp4 and docs/media/demo-review.gif.

Usage: python scripts/make_demo_media.py docs/media
Reads demo-raw.webm and waits.json (written by review-ui/scripts/record-demo.mjs). Waiting for
background tasks is sped up (shown, not cut), everything else plays at normal speed.
"""
import json
import subprocess
import sys
from pathlib import Path

SPEEDUP = 10   # waiting for processing / captions / downloads ...
MAX_WAIT = 6   # ... and no wait lasts longer than this many seconds in the final video


def segments(waits: list[dict], total: float) -> list[tuple[float, float, float]]:
    """(start, end, speed) covering the whole recording."""
    out, t = [], 0.0
    for w in sorted(waits, key=lambda w: w["start"]):
        if w["end"] - w["start"] < 1:
            continue
        if w["start"] > t:
            out.append((t, w["start"], 1.0))
        out.append((w["start"], w["end"], max(SPEEDUP, (w["end"] - w["start"]) / MAX_WAIT)))
        t = w["end"]
    if t < total:
        out.append((t, total, 1.0))
    return out


def new_time(t: float, segs: list[tuple[float, float, float]]) -> float:
    """Where moment t of the raw recording lands in the sped-up video."""
    out = 0.0
    for s, e, speed in segs:
        if t <= s:
            break
        out += (min(t, e) - s) / speed
    return out


def main(media: Path) -> None:
    raw = media / "demo-raw.webm"
    info = json.loads((media / "waits.json").read_text(encoding="utf-8"))
    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(raw)],
                                 capture_output=True, text=True, check=True).stdout.strip())
    segs = segments(info["waits"], total)
    parts = [f"[0:v]trim={s:.3f}:{e:.3f},setpts=(PTS-STARTPTS)/{speed}[v{i}]" for i, (s, e, speed) in enumerate(segs)]
    graph = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1[out]"
    mp4 = media / "demo.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-filter_complex", graph, "-map", "[out]",
                    "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p", "-r", "30",
                    "-movflags", "+faststart", str(mp4)], check=True)

    # A short GIF of the review step for the README (GitHub shows GIFs inline).
    start = new_time(info["marks"]["review"], segs)
    end = min(new_time(info["marks"]["export"], segs), start + 16)
    gif = media / "demo-review.gif"
    palette = media / "_palette.png"
    clip = f"trim={start:.2f}:{end:.2f},setpts=PTS-STARTPTS,fps=10,scale=960:-1:flags=lanczos"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vf", f"{clip},palettegen=stats_mode=diff", str(palette)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-i", str(palette), "-lavfi",
                    f"{clip}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4", str(gif)], check=True)
    palette.unlink()
    length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                                  capture_output=True, text=True, check=True).stdout.strip())
    print(f"raw {total:.0f} s -> demo.mp4 {length:.0f} s ({mp4.stat().st_size / 2**20:.1f} MB), "
          f"demo-review.gif {gif.stat().st_size / 2**20:.1f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "docs/media"))
