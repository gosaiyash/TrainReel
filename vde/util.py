"""Small helpers shared by all stages: ffmpeg/ffprobe calls and the manifest file."""
import json
import subprocess
from pathlib import Path

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ogv"}


def run(cmd: list[str]) -> str:
    """Run a command, raise with its stderr if it fails, return stdout."""
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {p.stderr.strip()[-500:]}")
    return p.stdout


def probe(path: Path) -> dict:
    """Return width, height, fps, frames and duration of the first video stream."""
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
               "-show_entries", "stream=width,height,r_frame_rate,nb_read_packets:format=duration",
               "-of", "json", str(path)])
    info = json.loads(out)
    s = info["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    fps, frames = round(int(num) / int(den), 3), int(s["nb_read_packets"])
    # Some WebM/Ogg files have no container duration: fall back to frames / fps.
    duration = float(info["format"].get("duration") or frames / fps)
    return {"width": int(s["width"]), "height": int(s["height"]),
            "fps": fps, "frames": frames, "duration": duration}


def read_manifest(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_manifest(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)  # atomic, so a crash never leaves half a manifest


def sha256(path: Path) -> str:
    """SHA-256 of a file, read in 1 MB chunks so big videos don't fill RAM."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
