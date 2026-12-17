"""Trainer-ready export (report item M1).

Each profile fixes fps, the frame-count rule (frames = mult*N + 1) and resolution buckets.
ffmpeg resamples fps, scales to cover the bucket, center-crops, and trims to the frame count.
"""
import hashlib
from pathlib import Path

from .util import run, sha256, write_manifest

PROFILES = {
    # Wan 2.1 and Wan 2.2 A14B train at 16 fps, 4N+1 frames, 480p buckets.
    "wan21": {"fps": 16, "mult": 4, "min": 17, "max": 81, "buckets": [(832, 480), (480, 832), (624, 624)]},
    "wan22": {"fps": 16, "mult": 4, "min": 17, "max": 81, "buckets": [(832, 480), (480, 832), (624, 624)]},
    "hunyuan": {"fps": 24, "mult": 4, "min": 17, "max": 129, "buckets": [(960, 544), (544, 960), (720, 720)]},
    # LTX-Video: 8N+1 frames, sides divisible by 32.
    "ltx": {"fps": 24, "mult": 8, "min": 17, "max": 121, "buckets": [(768, 512), (512, 768), (640, 640)]},
    # CogVideoX needs the same frame count in every batch: exactly 49 frames at 8 fps, 720x480.
    "cogvideox": {"fps": 8, "mult": 8, "min": 49, "max": 49, "buckets": [(720, 480)]},
    "generic": {"fps": None, "mult": 4, "min": 17, "max": 81, "buckets": None},
}


def frame_count(duration: float, fps: float, mult: int, lo: int, hi: int) -> int | None:
    """Largest mult*N+1 that fits in the clip and in [lo, hi]. None if the clip is too short."""
    avail = min(int(duration * fps) - 1, hi)  # -1: never ask ffmpeg for a frame it may not have
    n = ((avail - 1) // mult) * mult + 1 if avail >= 1 else 0
    return n if n >= lo else None


def pick_bucket(w: int, h: int, buckets: list[tuple[int, int]] | None) -> tuple[int, int]:
    if not buckets:
        return w // 16 * 16, h // 16 * 16
    return min(buckets, key=lambda b: abs(b[0] / b[1] - w / h))


def selected(rows: list[dict]) -> list[dict]:
    """A human accept always wins (even over a filter drop). Otherwise: kept clips, minus
    rejected ones; clips flagged for caption review need an explicit accept."""
    return [r for r in rows if r.get("review") == "accepted" or (
        r["status"] == "keep" and r.get("review") != "rejected" and not r.get("needs_review"))]


def resolve_profile(profile: str, custom: dict | None = None) -> dict:
    """A profile with the user's own fps / max frames / resolution on top. Frame counts stay mult*N+1
    and sides multiples of 16, because the trainers require that."""
    p = {**PROFILES[profile]}
    custom = custom or {}
    if custom.get("fps"):
        p["fps"] = max(1, int(custom["fps"]))
    if custom.get("max_frames"):
        m = p["mult"]
        p["max"] = max(m + 1, (int(custom["max_frames"]) - 1) // m * m + 1)
        p["min"] = min(p["min"], p["max"])
    if custom.get("width") and custom.get("height"):
        r16 = lambda v: max(64, int(v) // 16 * 16)
        p["buckets"] = [(r16(custom["width"]), r16(custom["height"]))]
    return p


def export(rows: list[dict], out_dir: Path, profile: str = "wan21", custom: dict | None = None,
           progress=None) -> list[dict]:
    p = resolve_profile(profile, custom)
    progress = progress or (lambda *a: None)
    out_dir = Path(out_dir).resolve()
    vids = out_dir / "videos"
    vids.mkdir(parents=True, exist_ok=True)
    done = []
    chosen = selected(rows)
    for i, r in enumerate(chosen):
        progress(i, len(chosen), f"Exporting {r['id']}")
        fps = p["fps"] or r["fps"]
        n = frame_count(r["duration"], fps, p["mult"], p["min"], p["max"])
        if n is None:
            continue
        w, h = pick_bucket(r["width"], r["height"], p["buckets"])
        dst = vids / f"{r['id']}.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-i", r["clip"], "-an",
             "-vf", f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1",
             "-frames:v", str(n), "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(dst)])
        dst.with_suffix(".txt").write_text(r["caption"], encoding="utf-8")
        done.append({**r, "export_path": dst, "frames_out": n, "size_out": (w, h), "fps_out": fps})
    # Trainers read the whole folder: remove clips from an earlier export that are no longer selected.
    keep = {d["export_path"].stem for d in done}
    for f in vids.iterdir():
        if f.suffix in (".mp4", ".txt") and f.stem not in keep:
            f.unlink()
    _write_side_files(done, out_dir, profile)
    write_dataset_record(done, out_dir, profile)
    return done


def write_dataset_record(done: list[dict], out_dir: Path, profile: str) -> str:
    """dataset.jsonl (one line per clip, with checksums) + VERSION.
    Version = hash of (id, file sha256, caption) for every clip, so any change makes a new version."""
    items = [{"id": d["id"], "file": f"videos/{d['export_path'].name}", "sha256": sha256(d["export_path"]),
              "caption": d["caption"], "caption_source": d.get("caption_source", "file"), "frames": d["frames_out"], "fps": d["fps_out"],
              "width": d["size_out"][0], "height": d["size_out"][1], "duration": round(d["frames_out"] / d["fps_out"], 3),
              "license": d["license"], "author": d["author"], "source": d["source"],
              "source_video": Path(d["source_video"]).name, "source_sha256": d.get("source_sha256"),
              "review": d.get("review"), "profile": profile} for d in done]
    key = "\n".join(sorted(f"{i['id']}|{i['sha256']}|{i['caption']}" for i in items))
    version = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    write_manifest(out_dir / "dataset.jsonl", items)
    (out_dir / "VERSION").write_text(version + "\n", encoding="utf-8")
    return version


def _write_side_files(done: list[dict], out_dir: Path, profile: str) -> None:
    rel = [f"videos/{d['export_path'].name}" for d in done]
    # finetrainers
    (out_dir / "videos.txt").write_text("".join(x + "\n" for x in rel), encoding="utf-8")
    (out_dir / "prompts.txt").write_text("".join(d["caption"].replace("\n", " ") + "\n" for d in done),
                                         encoding="utf-8")
    # musubi-tuner
    w, h = done[0]["size_out"] if done else (832, 480)
    frames = sorted({d["frames_out"] for d in done}) or [1]
    (out_dir / "dataset.toml").write_text(
        f'[general]\nresolution = [{w}, {h}]\ncaption_extension = ".txt"\nbatch_size = 1\n'
        f'enable_bucket = true\nbucket_no_upscale = false\n\n[[datasets]]\n'
        f'video_directory = "{(out_dir / "videos").as_posix()}"\n'
        f'cache_directory = "{(out_dir / "cache").as_posix()}"\n'
        f'target_frames = {frames}\nframe_extraction = "head"\n', encoding="utf-8")
    # attribution (license gate output)
    lines = [f"# Attribution ({profile} export, {len(done)} clips)\n",
             "| Clip | Source file | License | Author | Source |", "|---|---|---|---|---|"]
    lines += [f"| {d['id']} | {Path(d['source_video']).name} | {d['license']} | {d['author']} | {d['source']} |"
              for d in done]
    sa = sorted({d["license"] for d in done if "-SA-" in d["license"]})
    if sa:
        lines += ["", f"Contains share-alike material ({', '.join(sa)}): adaptations of these clips must be "
                  "shared under the same license. Credit every author above when you publish."]
    (out_dir / "ATTRIBUTION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
