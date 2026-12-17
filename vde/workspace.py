"""The app's project folder (a "workspace") and its long-running jobs.

    <workspace>/
      settings.json        choices made in the app (footage folder, clip length, export target, ...)
      footage/             default footage folder; Commons downloads go to <footage>/commons/
      run/                 manifest.jsonl, clips/, filters.json (what `vde run` writes)
      datasets/<name>/     exports

Jobs (download, process, captions, export, ...) take minutes, so they run one at a time in a
background thread and report progress; the page polls GET /api/jobs.
"""
import json
import os
import string
import subprocess
import sys
import threading
import time
import traceback
from collections import Counter
from pathlib import Path

from .export import PROFILES
from .ingest import ALLOWED_LICENSES, _license_for
from .pipeline import DEFAULTS, apply_filters, estimate_raw_needed, load_filters, save_filters
from .util import VIDEO_EXTS, read_manifest, write_manifest

DEFAULT_SETTINGS = {
    "footage_dir": None,          # None = <workspace>/footage
    "default_caption": "",        # used when a video has no caption file
    "clip_min": 1.0,              # shortest clip kept (s)
    "clip_max": 10.0,             # longest clip cut (s)
    "use_ai": True,               # image model for visual quality, duplicates, captions check
    "target_clips": 200,
    "fetch": {"categories": ["Videos of waterfalls"], "max_videos": 20, "max_mb": 500},
    "export": {"name": "dataset", "profile": "wan21", "custom": {}},
}

PROFILE_INFO = {  # what each export target means, in words a user can choose from
    "wan21": "Wan 2.1 (musubi-tuner, diffusion-pipe)",
    "wan22": "Wan 2.2 A14B",
    "hunyuan": "HunyuanVideo",
    "ltx": "LTX-Video",
    "cogvideox": "CogVideoX",
    "generic": "Keep the source frame rate and size",
}


def _merge(base: dict, extra: dict) -> dict:
    out = {**base}
    for k, v in (extra or {}).items():
        out[k] = _merge(base[k], v) if isinstance(base.get(k), dict) and isinstance(v, dict) else v
    return out


def browse(path: str | None) -> dict:
    """Folders under `path` (or the drives / home when empty), with how many videos each holds."""
    if not path:
        if os.name == "nt":
            drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
            return {"path": "", "parent": None, "videos_here": 0,
                    "dirs": [{"name": d, "path": d} for d in drives] + [{"name": "Home", "path": str(Path.home())}]}
        path = str(Path.home())
    p = Path(path).expanduser().resolve()
    while not p.is_dir() and p.parent != p:  # a folder that does not exist yet: start at its nearest parent
        p = p.parent
    if not p.is_dir():
        raise FileNotFoundError(f"Not a folder: {path}")
    dirs = []
    try:
        entries = sorted(p.iterdir(), key=lambda x: x.name.lower())
    except PermissionError:
        entries = []
    for d in entries:
        if d.is_dir() and not d.name.startswith((".", "$")):
            dirs.append({"name": d.name, "path": str(d)})
    videos = sum(1 for f in entries if f.is_file() and f.suffix.lower() in VIDEO_EXTS)
    parent = str(p.parent) if p.parent != p else ""
    return {"path": str(p), "parent": parent, "dirs": dirs, "videos_here": videos}


def _free_gpu() -> None:
    """Give back GPU memory the finished task cached, so an idle app does not starve other GPU programs
    (a second process loading a model on a full 6 GB card can crash the driver instead of erroring)."""
    import gc
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()


class Jobs:
    """One background job at a time, with progress the page can poll."""

    def __init__(self):
        self.current: dict | None = None
        self._lock = threading.Lock()

    def busy(self) -> bool:
        return bool(self.current and self.current["state"] == "running")

    def start(self, kind: str, fn, after=None) -> dict:
        """fn(progress) does the work and returns a JSON-able result; after(result) runs when it succeeds."""
        with self._lock:
            if self.busy():
                raise RuntimeError(f"Another task is still running: {self.current['kind']}")
            job = {"id": int(time.time() * 1000), "kind": kind, "state": "running", "done": 0, "total": 0,
                   "message": "Starting", "result": None, "error": None, "started": time.time(), "finished": None}
            self.current = job

        def progress(done: int, total: int, message: str = "") -> None:
            job.update(done=done, total=total, message=message or job["message"])

        def work():
            try:
                job["result"] = fn(progress)
                job["state"] = "done"
                job["message"] = "Finished"
                if after:
                    after(job["result"])
            except Exception as e:  # shown to the user; the full trace goes to the console
                traceback.print_exc()
                job["state"], job["error"] = "failed", f"{type(e).__name__}: {e}"[:500]
            finally:
                _free_gpu()
                job["finished"] = time.time()

        threading.Thread(target=work, daemon=True).start()
        return job

    def status(self) -> dict | None:
        return dict(self.current) if self.current else None


class Workspace:
    def __init__(self, root: Path, run_dir: Path | None = None):
        self.root = Path(root).resolve()
        self.run_dir = Path(run_dir).resolve() if run_dir else self.root / "run"
        self.jobs = Jobs()

    # ---------- paths and settings ----------
    @property
    def manifest(self) -> Path:
        return self.run_dir / "manifest.jsonl"

    @property
    def datasets_dir(self) -> Path:
        return self.root / "datasets"

    @property
    def settings_file(self) -> Path:
        return self.root / "settings.json"

    def settings(self) -> dict:
        saved = json.loads(self.settings_file.read_text(encoding="utf-8")) if self.settings_file.exists() else {}
        return _merge(DEFAULT_SETTINGS, saved)

    def update_settings(self, change: dict) -> dict:
        s = _merge(self.settings(), change)
        if s["export"]["profile"] not in PROFILES:
            raise ValueError(f"Unknown export target: {s['export']['profile']}")
        if not 0.5 <= float(s["clip_min"]) <= float(s["clip_max"]) <= 60:
            raise ValueError("Clip length must be 0.5-60 s, and the shortest no longer than the longest")
        self.root.mkdir(parents=True, exist_ok=True)
        self.settings_file.write_text(json.dumps(s, indent=2), encoding="utf-8")
        return s

    def footage_dir(self) -> Path:
        d = self.settings()["footage_dir"]
        return Path(d) if d else self.root / "footage"

    def rows(self) -> list[dict]:
        return read_manifest(self.manifest)

    # ---------- footage ----------
    def footage(self) -> dict:
        d = self.footage_dir()
        folder = json.loads((d / "licenses.json").read_text(encoding="utf-8")) if (d / "licenses.json").exists() else {}
        videos = []
        if d.is_dir():
            for v in sorted(p for p in d.rglob("*") if p.suffix.lower() in VIDEO_EXTS and ".preview" not in p.name):
                lic = _license_for(v, folder) or {}
                ok = lic.get("license") in ALLOWED_LICENSES
                videos.append({"name": str(v.relative_to(d)), "size_mb": round(v.stat().st_size / 2**20, 1),
                               "license": lic.get("license"), "author": lic.get("author", ""),
                               "usable": ok, "has_caption": v.with_suffix(".txt").exists()})
        return {"dir": str(d), "exists": d.is_dir(), "videos": videos,
                "count": len(videos), "usable": sum(v["usable"] for v in videos),
                "size_mb": round(sum(v["size_mb"] for v in videos), 1),
                "licenses": dict(Counter(v["license"] or "none" for v in videos))}

    def set_folder_license(self, license: str, author: str = "") -> dict:
        """Give every video in the footage folder that has no license of its own this license."""
        if license not in ALLOWED_LICENSES:
            raise ValueError(f"Not an allowed license: {license}")
        d = self.footage_dir()
        d.mkdir(parents=True, exist_ok=True)
        f = d / "licenses.json"
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        data["*"] = {"license": license, "author": author, "source": ""}
        f.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return self.footage()

    # ---------- overview ----------
    def overview(self) -> dict:
        rows = self.rows()
        s = self.settings()
        run = None
        if rows:
            sources = len({r["source_video"] for r in rows})
            exportable = [r for r in rows if r.get("review") == "accepted" or (
                r["status"] == "keep" and r.get("review") != "rejected" and not r.get("needs_review"))]
            run = {"clips": len(rows), "sources": sources,
                   "kept": sum(r["status"] == "keep" for r in rows),
                   "needs_check": sum(r["status"] == "keep" and bool(r.get("needs_review")) for r in rows),
                   "accepted": sum(r.get("review") == "accepted" for r in rows),
                   "rejected": sum(r.get("review") == "rejected" for r in rows),
                   "ready_to_export": len(exportable),
                   "captioned": sum(r.get("caption_source") == "vlm" for r in rows),
                   "reasons": dict(Counter(x for r in rows for x in r.get("reasons", []))),
                   "estimate": estimate_raw_needed(rows, sources, int(s["target_clips"]))}
        return {"workspace": str(self.root), "settings": s, "footage": self.footage(), "run": run,
                "datasets": self.datasets(), "filters": {"defaults": DEFAULTS, "own": load_filters(self.manifest)},
                "profiles": {k: {**v, "buckets": v["buckets"], "label": PROFILE_INFO[k]} for k, v in PROFILES.items()},
                "licenses": sorted(ALLOWED_LICENSES), "job": self.jobs.status()}

    def datasets(self) -> list[dict]:
        from .versioning import load_dataset
        out = []
        if self.datasets_dir.is_dir():
            for d in sorted(self.datasets_dir.iterdir()):
                if (d / "dataset.jsonl").exists():
                    ds = load_dataset(d)
                    clips = ds["clips"]
                    out.append({"name": d.name, "path": str(d), "version": ds["version"], "clips": len(clips),
                                "profile": clips[0]["profile"] if clips else None,
                                "seconds": round(sum(c["duration"] for c in clips), 1),
                                "has_summary": (d / "TRAINING_CONTENT_SUMMARY.md").exists(),
                                "updated": (d / "dataset.jsonl").stat().st_mtime})
        return out

    # ---------- quality rules ----------
    def preview_filters(self, own: dict) -> dict:
        rows = apply_filters(self.rows(), own)
        return {"kept": sum(r["status"] == "keep" for r in rows), "clips": len(rows),
                "needs_check": sum(r["status"] == "keep" and r["needs_review"] for r in rows),
                "reasons": dict(Counter(x for r in rows for x in r["reasons"]))}

    def save_filters(self, own: dict) -> dict:
        rows = apply_filters(self.rows(), own)
        write_manifest(self.manifest, rows)
        save_filters(self.manifest.with_name("filters.json"), {**DEFAULTS, **own})
        return self.preview_filters(own)

    # ---------- jobs ----------
    def job(self, kind: str, params: dict, after=None) -> dict:
        fn = getattr(self, f"_job_{kind}", None)
        if fn is None:
            raise ValueError(f"Unknown task: {kind}")
        if kind in ("caption", "export", "rescore", "shoteval") and not self.manifest.exists():
            raise ValueError("Process your footage first")
        if kind == "export":  # check the name now, so the user gets the message at once
            params = {**params, "name": self._dataset_name(params.get("name"))}
        return self.jobs.start(kind, lambda progress: fn(progress, **params), after)

    def _job_preview_commons(self, progress, categories=None, max_videos=None, max_mb=None):
        from .commons import fetch
        f = self.settings()["fetch"]
        return fetch(self.footage_dir() / "commons", categories or f["categories"], max_videos=int(max_videos or f["max_videos"]),
                     max_total_mb=float(max_mb or f["max_mb"]), dry_run=True, progress=progress)

    def _job_fetch(self, progress, categories=None, max_videos=None, max_mb=None):
        from .commons import fetch
        f = self.settings()["fetch"]
        return fetch(self.footage_dir() / "commons", categories or f["categories"], max_videos=int(max_videos or f["max_videos"]),
                     max_total_mb=float(max_mb or f["max_mb"]), progress=progress)

    def _job_process(self, progress):
        from .pipeline import carry_over, run
        s = self.settings()
        if not self.footage()["usable"]:
            raise ValueError("No usable videos: add footage and make sure each video has a license")
        old = self.rows()
        own = load_filters(self.manifest)
        rows = run(self.footage_dir(), self.run_dir, s["default_caption"], use_clip=bool(s["use_ai"]),
                   thresholds=own, clip_min=float(s["clip_min"]), clip_max=float(s["clip_max"]), progress=progress)
        kept_work = carry_over(old, rows)
        apply_filters(rows, own)
        write_manifest(self.manifest, rows)
        return {"clips": len(rows), "kept": sum(r["status"] == "keep" for r in rows), "kept_reviews": kept_work}

    def _job_caption(self, progress, all_clips=False):
        from .caption import caption_manifest
        done = caption_manifest(self.manifest, all_clips=bool(all_clips), progress=progress)
        return {"captioned": len(done), "needs_check": sum(r["needs_review"] for r in done)}

    def _job_rescore(self, progress):
        from .pipeline import rescore_manifest
        rows = rescore_manifest(self.manifest, use_clip=bool(self.settings()["use_ai"]), progress=progress)
        return {"clips": len(rows), "kept": sum(r["status"] == "keep" for r in rows)}

    def _job_export(self, progress, name=None, profile=None, custom=None):
        from .export import export
        from .summary import write_summary
        from .versioning import diff_records, load_dataset
        e = self.settings()["export"]
        out = self.datasets_dir / self._dataset_name(name)
        before = load_dataset(out)
        done = export(self.rows(), out, profile or e["profile"], custom if custom is not None else e["custom"],
                      progress=progress)
        progress(len(done), len(done), "Writing the training summary")
        write_summary(self.manifest, out)
        changes = diff_records(before, load_dataset(out)) if before["clips"] else None
        return {"name": name, "path": str(out), "clips": len(done), "changes": changes}

    def _dataset_name(self, name: str | None) -> str:
        name = (name or self.settings()["export"]["name"]).strip()
        if not name or any(c in name for c in '\\/:*?"<>|') or name.startswith("."):
            raise ValueError('Pick a dataset name without \\ / : * ? " < > | (and not starting with a dot)')
        return name

    def _job_bench(self, progress):
        from .bench import bench
        progress(0, 1, "Running the full pipeline on your footage and timing it")
        return bench(self.footage_dir(), self.root / "speed_test", use_clip=bool(self.settings()["use_ai"]))

    def _job_shoteval(self, progress):
        from .shoteval import evaluate_splitter, make_testset
        pool = [Path(r["clip"]) for r in self.rows() if r["status"] == "keep" and r["duration"] >= 5]
        if len(pool) < 5:
            raise ValueError("Needs at least 5 kept clips of 5 s or more")
        progress(0, 2, "Building test videos with known cuts")
        truth = make_testset(pool, self.root / "shot_eval", n_videos=10)
        progress(1, 2, "Cutting the test videos")
        return evaluate_splitter(truth)

    # ---------- misc ----------
    def open_folder(self, path: str) -> None:
        """Show a folder in the file manager. Only folders of this project."""
        p = Path(path).resolve()
        allowed = [self.root, self.footage_dir().resolve(), self.run_dir]
        if not any(p == a or a in p.parents for a in allowed) or not p.is_dir():
            raise ValueError("Can only open folders of this project")
        if os.name == "nt":
            os.startfile(p)  # noqa: S606 - local desktop tool, path checked above
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)])
