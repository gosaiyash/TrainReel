"""Dataset versions (report item S5): read an export's dataset.jsonl and compare two exports."""
from pathlib import Path

from .util import read_manifest


def load_dataset(folder: Path) -> dict:
    folder = Path(folder)
    version = (folder / "VERSION").read_text(encoding="utf-8").strip() if (folder / "VERSION").exists() else None
    return {"version": version, "clips": read_manifest(folder / "dataset.jsonl")}


def diff(old: Path, new: Path) -> dict:
    """Clips added, removed, and changed (video content and/or caption) between two exports."""
    a, b = load_dataset(old), load_dataset(new)
    old_by, new_by = {c["id"]: c for c in a["clips"]}, {c["id"]: c for c in b["clips"]}
    changed = []
    for cid in sorted(old_by.keys() & new_by.keys()):
        o, n = old_by[cid], new_by[cid]
        what = (["content"] if o["sha256"] != n["sha256"] else []) + (["caption"] if o["caption"] != n["caption"] else [])
        if what:
            changed.append({"id": cid, "what": what})
    return {"version_old": a["version"], "version_new": b["version"],
            "added": sorted(new_by.keys() - old_by.keys()), "removed": sorted(old_by.keys() - new_by.keys()),
            "changed": changed}
