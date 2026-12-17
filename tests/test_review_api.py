import json
import threading
import urllib.parse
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


def test_poster_and_hd_preview_are_cacheable(server):
    base, _ = server
    with urllib.request.urlopen(base + "/poster/a") as r:
        assert r.headers["Content-Type"] == "image/jpeg" and r.read(3) == b"\xff\xd8\xff"  # JPEG
        assert r.headers["Cache-Control"] == "max-age=86400"
    with urllib.request.urlopen(base + "/media/a/hd") as r:
        assert r.headers["Content-Type"] == "video/mp4" and len(r.read()) > 1000
    with urllib.request.urlopen(base + "/api/clips") as r:
        assert r.headers["Cache-Control"] == "no-cache"  # decisions must never come from a stale cache
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(base + "/media/a/huge")
    assert e.value.code == 404


def test_prewarm_makes_posters_and_previews(tmp_path):
    from vde.review import prewarm
    clips = [make_video(tmp_path / f"{n}.mp4", seconds=1) for n in ("k", "d")]
    rows = [{"id": "d", "clip": str(clips[1]), "status": "drop"}, {"id": "k", "clip": str(clips[0]), "status": "keep"},
            {"id": "broken", "clip": str(tmp_path / "missing.mp4"), "status": "keep"}]
    assert prewarm(rows) == 2  # the broken clip is skipped, the rest still done
    for c in clips:
        assert c.with_name(c.stem + ".poster.jpg").exists() and c.with_name(c.stem + ".preview.mp4").exists()


def test_non_ascii_clip_id(server):
    base, m = server
    rows = read_manifest(m)
    rows[0]["id"] = "Stralsund_Rügendamm_s000_04"
    write_manifest(m, rows)
    url = base + "/poster/" + urllib.parse.quote("Stralsund_Rügendamm_s000_04")  # what the browser sends
    with urllib.request.urlopen(url) as r:
        assert r.headers["Content-Type"] == "image/jpeg"


def test_poster_for_non_ascii_file_name(tmp_path):
    from vde.review import poster
    clip = make_video(tmp_path / "Stralsund_Rügendamm_s000_04.mp4", seconds=1)
    p = poster(clip)
    assert p.name == "Stralsund_Rügendamm_s000_04.poster.jpg" and p.read_bytes()[:3] == b"\xff\xd8\xff"
    assert sorted(f.name for f in tmp_path.iterdir()) == [clip.name, p.name]  # no stray temp files


def test_manifest_is_reread_after_a_change(server):
    base, m = server
    rows = read_manifest(m)
    rows[0]["caption"] = "changed outside the server"
    write_manifest(m, rows)
    assert json.loads(call(base + "/api/clips")[1])[0]["caption"] == "changed outside the server"
