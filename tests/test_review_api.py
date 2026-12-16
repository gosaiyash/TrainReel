import json
import threading
import urllib.request

import pytest

from conftest import make_video
from vde.review import make_server
from vde.util import read_manifest, write_manifest


@pytest.fixture
def server(tmp_path):
    clip = make_video(tmp_path / "a.mp4", seconds=1)
    rows = [{"id": "a", "clip": str(clip), "status": "keep", "aesthetic": 6.0, "review": None},
            {"id": "b", "clip": str(clip), "status": "keep", "aesthetic": 4.0, "review": None},
            {"id": "c", "clip": str(clip), "status": "drop", "aesthetic": 9.0, "review": None}]
    m = tmp_path / "manifest.jsonl"
    write_manifest(m, rows)
    ui = tmp_path / "ui"; ui.mkdir(); (ui / "index.html").write_text("<app-root></app-root>")
    srv = make_server(m, 0, ui)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", m
    srv.shutdown()


def call(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return r.headers.get("Content-Type"), r.read()


def test_get_clips_and_ui(server):
    base, _ = server
    _, body = call(base + "/api/clips")
    assert [r["id"] for r in json.loads(body)] == ["a", "b", "c"]
    assert b"app-root" in call(base + "/some/route")[1]  # SPA fallback
    with urllib.request.urlopen(base + "/") as r:
        assert r.headers["Cache-Control"] == "no-cache"


def test_review_and_bulk(server):
    base, m = server
    call(base + "/api/review", {"id": "b", "review": "rejected"})
    assert json.loads(call(base + "/api/bulk", {"field": "aesthetic", "min": 5})[1]) == {"changed": 1}
    assert [r["review"] for r in read_manifest(m)] == ["accepted", "rejected", None]  # dropped clip untouched


def test_bad_review_value(server):
    base, _ = server
    with pytest.raises(urllib.error.HTTPError) as e:
        call(base + "/api/review", {"id": "a", "review": "maybe"})
    assert e.value.code == 400


def test_preview_media(server):
    base, _ = server
    ctype, data = call(base + "/media/a")
    assert ctype == "video/mp4" and len(data) > 1000


def test_edit_caption(server):
    base, m = server
    call(base + "/api/caption", {"id": "a", "caption": "  a waterfall  "})
    row = read_manifest(m)[0]
    assert row["caption"] == "a waterfall" and row["caption_edited"] is True
    with pytest.raises(urllib.error.HTTPError) as e:
        call(base + "/api/caption", {"id": "a", "caption": " "})
    assert e.value.code == 400
