"""Bring-your-own-footage ingest with a per-file license gate.

Unknown or missing license = reject. We never guess a license.
"""
import json
from pathlib import Path

from .util import VIDEO_EXTS

# CC BY / BY-SA 2.0-4.0 all allow commercial use with attribution (BY-SA: share-alike).
ALLOWED_LICENSES = {"CC0-1.0", "PDM", "OWNED"} | {f"CC-{k}-{v}" for k in ("BY", "BY-SA") for v in ("2.0", "2.5", "3.0", "4.0")}


def _license_for(video: Path, folder_licenses: dict) -> dict | None:
    sidecar = video.with_name(video.stem + ".license.json")
    if sidecar.exists():
        return json.loads(sidecar.read_text(encoding="utf-8"))
    return folder_licenses.get(video.name) or folder_licenses.get("*")


def ingest(folder: Path) -> tuple[list[dict], list[dict]]:
    """Return (accepted, rejected). Each item: {path, license, author, source} or {path, reason}."""
    folder = Path(folder)
    folder_file = folder / "licenses.json"
    folder_licenses = json.loads(folder_file.read_text(encoding="utf-8")) if folder_file.exists() else {}
    accepted, rejected = [], []
    for video in sorted(p for p in folder.rglob("*") if p.suffix.lower() in VIDEO_EXTS):
        lic = _license_for(video, folder_licenses)
        if not lic or lic.get("license") not in ALLOWED_LICENSES:
            rejected.append({"path": str(video), "reason": "license_unknown",
                             "license": (lic or {}).get("license")})
            continue
        accepted.append({"path": str(video), "license": lic["license"],
                         "author": lic.get("author", ""), "source": lic.get("source", "")})
    return accepted, rejected
