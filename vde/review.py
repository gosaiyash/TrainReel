"""Tiny review server (report item S4), Python stdlib only.

GET  /api/clips            manifest rows
POST /api/review           {"id": ..., "review": "accepted" | "rejected" | null}
POST /api/caption          {"id": ..., "caption": "..."}  fix a caption (marks caption_edited)
POST /api/bulk             {"field": "aesthetic", "min": 5.5}  accept kept clips with field >= min
GET  /media/<id>           low-res looping preview (240 px wide mp4, made once and cached)
GET  /*                    the built Angular app (review-ui/dist/review-ui/browser)
"""
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .util import read_manifest, run, write_manifest

UI_DIR = Path(__file__).resolve().parent.parent / "review-ui" / "dist" / "review-ui" / "browser"
_lock = threading.Lock()


def preview(clip: Path) -> Path:
    p = clip.with_name(clip.stem + ".preview.mp4")
    if not p.exists():
        run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-an", "-vf", "scale=240:-2",
             "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(p)])
    return p


def make_server(manifest: Path, port: int = 8765, ui_dir: Path = UI_DIR) -> ThreadingHTTPServer:
    manifest = Path(manifest)

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(ui_dir), **kw)

        def log_message(self, *a):  # keep the console quiet
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-cache")  # a rebuilt UI shows up on reload
            super().end_headers()

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/clips":
                return self._json(read_manifest(manifest))
            if self.path.startswith("/media/"):
                cid = self.path.split("/")[-1]
                row = next((r for r in read_manifest(manifest) if r["id"] == cid), None)
                if not row:
                    return self._json({"error": "not found"}, 404)
                data = preview(Path(row["clip"])).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            if not (ui_dir / self.path.lstrip("/").split("?")[0]).is_file():
                self.path = "/index.html"  # single-page app fallback
            return super().do_GET()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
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

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(manifest: Path, port: int = 8765) -> None:
    srv = make_server(manifest, port)
    print(f"review UI: http://127.0.0.1:{srv.server_port}  (Ctrl+C to stop)")
    srv.serve_forever()
