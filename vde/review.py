"""Server for the TrainReel app (sources, processing, review, export), Python stdlib only.

GET  /api/project          everything the app shows: settings, footage, run summary, exports, current task
POST /api/settings         save settings (partial)
GET  /api/fs?path=         folders to pick a footage folder from
POST /api/footage/license  {"license", "author"}  license for every video in the footage folder without one
POST /api/filters/preview  {thresholds}  how many clips the quality rules would keep (nothing saved)
POST /api/filters          {thresholds}  apply and save the quality rules
POST /api/jobs             {"kind", "params"}  start a task: preview_commons, fetch, process, caption,
                           rescore, export, bench, shoteval
GET  /api/jobs             the current / last task with its progress
POST /api/open             {"path"}  show a project folder in the file manager
GET  /api/datasets/<name>/summary   the training content summary (markdown)
GET  /api/clips            manifest rows
POST /api/review           {"id": ..., "review": "accepted" | "rejected" | null}
POST /api/caption          {"id": ..., "caption": "..."}  fix a caption (marks caption_edited)
POST /api/bulk             {"field": "aesthetic", "min": 5.5}  accept kept clips with field >= min
GET  /poster/<id>          JPEG of the clip's middle frame (instant thumbnail, made once and cached)
GET  /media/<id>           looping preview, 320 px wide (grid cards)
GET  /media/<id>/hd        looping preview, 720 px wide (detail panel)
GET  /*                    the built Angular app (review-ui/dist/review-ui/browser)

Speed (measured on 404 real clips): a preview made on demand took 0.3-0.8 s, a cached one 0.007 s.
So posters come first, a background worker makes every preview when the server starts (kept clips
first), and posters/previews are browser-cacheable. The page and the API stay `no-cache`.
"""
import json
import os
import threading
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2

from .util import read_manifest, run, write_manifest
from .pipeline import DEFAULTS
from .workspace import Workspace, browse

UI_DIR = Path(__file__).resolve().parent.parent / "review-ui" / "dist" / "review-ui" / "browser"
SIZES = {"": 320, "hd": 720}
_lock = threading.Lock()


def _replace(tmp: Path, dst: Path) -> Path:
    os.replace(tmp, dst)  # atomic: two requests making the same file never leave half a file
    return dst


def preview(clip: Path, size: str = "") -> Path:
    suffix = f".preview{'-' + size if size else ''}.mp4"
    p = clip.with_name(clip.stem + suffix)
    if not p.exists():
        tmp = p.with_name(f"{p.stem}.{threading.get_ident()}.tmp.mp4")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-an", "-vf", f"scale={SIZES[size]}:-2",
             "-c:v", "libx264", "-crf", "28", "-preset", "veryfast", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", str(tmp)])
        _replace(tmp, p)
    return p


def poster(clip: Path) -> Path:
    p = clip.with_name(clip.stem + ".poster.jpg")
    if not p.exists():
        cap = cv2.VideoCapture(str(clip))
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) // 2)
        ok, frame = cap.read()
        cap.release()
        if not ok:
            raise FileNotFoundError(f"cannot read a frame from {clip}")
        h, w = frame.shape[:2]
        frame = cv2.resize(frame, (480, max(2, round(h * 480 / w))), interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
        # cv2.imwrite garbles non-ASCII paths on Windows ("Rügendamm" -> "RÃ¼gendamm"): let Python write it
        tmp = p.with_name(f"{p.stem}.{threading.get_ident()}.tmp.jpg")
        tmp.write_bytes(jpg.tobytes())
        _replace(tmp, p)
    return p


def prewarm(rows: list[dict], stop: threading.Event | None = None) -> int:
    """Make every poster and grid preview ahead of time, kept clips first. Returns how many clips."""
    order = sorted(rows, key=lambda r: (r.get("status") != "keep", not r.get("needs_review")))
    done = 0
    for r in order:
        if stop is not None and stop.is_set():
            break
        try:
            poster(Path(r["clip"]))
            preview(Path(r["clip"]))
            done += 1
        except Exception:  # a broken clip must not stop the rest
            continue
    return done


class _Manifest:
    """Read the manifest once and again only when the file changes (every request used to re-parse it)."""

    def __init__(self, path: Path):
        self.path, self._key, self._rows, self._by_id = Path(path), None, [], {}

    def rows(self) -> list[dict]:
        st = self.path.stat()
        if (st.st_mtime_ns, st.st_size) != self._key:
            self._rows = read_manifest(self.path)
            self._by_id = {r["id"]: r for r in self._rows}
            self._key = (st.st_mtime_ns, st.st_size)
        return self._rows

    def get(self, cid: str) -> dict | None:
        self.rows()
        return self._by_id.get(cid)


REWRITES_MANIFEST = {"process", "caption", "rescore"}


def make_server(target, port: int = 8765, ui_dir: Path = UI_DIR) -> ThreadingHTTPServer:
    """target: a Workspace, or a manifest path (old `vde review <manifest>`: that run's folder is the project)."""
    ws = target if isinstance(target, Workspace) else Workspace(Path(target).parent, run_dir=Path(target).parent)
    manifest = ws.manifest
    cache = _Manifest(manifest)

    def after_job(kind):
        def done(_result):
            if kind in REWRITES_MANIFEST and manifest.exists():  # new clips: make their thumbnails now
                threading.Thread(target=prewarm, args=(read_manifest(manifest),), daemon=True).start()
        return done

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            self._cache_control = "no-cache"  # page + API: a rebuilt UI or new decisions show on reload
            super().__init__(*a, directory=str(ui_dir), **kw)

        def log_message(self, *a):  # keep the console quiet
            pass

        def end_headers(self):
            self.send_header("Cache-Control", self._cache_control)
            super().end_headers()

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path: Path, ctype: str):
            data = path.read_bytes()
            self._cache_control = "max-age=86400"  # posters and previews never change for a clip id
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/clips":
                return self._json(cache.rows() if manifest.exists() else [])
            if path == "/api/project":
                return self._json(ws.overview())
            if path == "/api/jobs":
                return self._json(ws.jobs.status())
            if path == "/api/fs":
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                try:
                    return self._json(browse(q.get("path", [""])[0]))
                except FileNotFoundError as e:
                    return self._json({"error": str(e)}, 404)
            if path.startswith("/api/datasets/") and path.endswith("/summary"):
                name = urllib.parse.unquote(path.split("/")[3])
                f = ws.datasets_dir / name / "TRAINING_CONTENT_SUMMARY.md"
                if "/" in name or "\\" in name or name.startswith(".") or not f.exists():
                    return self._json({"error": "not found"}, 404)
                return self._json({"markdown": f.read_text(encoding="utf-8")})
            if path.startswith(("/media/", "/poster/")):
                # media/<id>[/hd] or poster/<id>; ids can be non-ASCII ("Rügendamm"), which browsers %-encode
                parts = [urllib.parse.unquote(p) for p in path.strip("/").split("/")]
                row = cache.get(parts[1]) if len(parts) > 1 else None
                size = parts[2] if len(parts) > 2 else ""
                if not row or size not in SIZES:
                    return self._json({"error": "not found"}, 404)
                try:
                    if parts[0] == "poster":
                        return self._file(poster(Path(row["clip"])), "image/jpeg")
                    return self._file(preview(Path(row["clip"]), size), "video/mp4")
                except (RuntimeError, FileNotFoundError) as e:
                    return self._json({"error": str(e)[:200]}, 500)
            if not (ui_dir / path.lstrip("/")).is_file():
                self.path = "/index.html"  # single-page app fallback
            return super().do_GET()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            try:
                handled = self._app_post(body)
            except (ValueError, RuntimeError, FileNotFoundError) as e:
                return self._json({"error": str(e)}, 409 if isinstance(e, RuntimeError) else 400)
            if handled is not None:
                return self._json(handled)
            job = ws.jobs.status()
            if job and job["state"] == "running" and job["kind"] in REWRITES_MANIFEST:
                return self._json({"error": "Wait until the current task finishes: it rewrites the clip list"}, 409)
            with _lock:
                rows = read_manifest(manifest)
                if self.path == "/api/review":
                    if body.get("review") not in ("accepted", "rejected", None):
                        return self._json({"error": "bad review value"}, 400)
                    hit = [r for r in rows if r["id"] == body.get("id")]
                    if not hit:
                        return self._json({"error": "not found"}, 404)
                    hit[0]["review"] = body["review"]
                    changed = 1
                elif self.path == "/api/caption":
                    hit = [r for r in rows if r["id"] == body.get("id")]
                    cap = str(body.get("caption", "")).strip()
                    if not hit or not cap:
                        return self._json({"error": "need an existing id and a non-empty caption"}, 400)
                    hit[0]["caption"], hit[0]["caption_edited"] = cap, True
                    changed = 1
                elif self.path == "/api/bulk":
                    field, lo = body["field"], float(body["min"])
                    changed = 0
                    for r in rows:
                        if r["status"] == "keep" and r.get("review") is None and (r.get(field) or 0) >= lo:
                            r["review"] = "accepted"; changed += 1
                else:
                    return self._json({"error": "unknown endpoint"}, 404)
                write_manifest(manifest, rows)
            return self._json({"changed": changed})

        def _app_post(self, body: dict):
            """App endpoints. Returns the response, or None when the path is a review endpoint."""
            if self.path == "/api/settings":
                return ws.update_settings(body)
            if self.path == "/api/footage/license":
                return ws.set_folder_license(body.get("license", ""), body.get("author", ""))
            if self.path in ("/api/filters", "/api/filters/preview"):
                if not manifest.exists():
                    raise ValueError("Process your footage first")
                own = {k: float(v) for k, v in (body.get("thresholds") or {}).items() if k in DEFAULTS}
                if self.path == "/api/filters/preview":
                    return ws.preview_filters(own)
                job = ws.jobs.status()
                if job and job["state"] == "running" and job["kind"] in REWRITES_MANIFEST:
                    raise RuntimeError("Wait until the current task finishes: it rewrites the clip list")
                with _lock:
                    return ws.save_filters(own)
            if self.path == "/api/jobs":
                kind = body.get("kind", "")
                return ws.job(kind, body.get("params") or {}, after=after_job(kind))
            if self.path == "/api/open":
                ws.open_folder(body.get("path", ""))
                return {"opened": True}
            return None

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(target, port: int = 8765) -> None:
    srv = make_server(target, port)
    ws_manifest = target.manifest if isinstance(target, Workspace) else Path(target)
    if ws_manifest.exists():
        threading.Thread(target=prewarm, args=(read_manifest(ws_manifest),), daemon=True).start()
    print(f"review UI: http://127.0.0.1:{srv.server_port}  (Ctrl+C to stop)")
    print("thumbnails and previews are made in the background, kept clips first")
    srv.serve_forever()
