"""The app backend: workspace settings, footage, jobs and the HTTP API (CPU only)."""
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from conftest import concat, license_for, make_video
from vde.export import export, resolve_profile
from vde.pipeline import carry_over
from vde.review import make_server
from vde.util import probe, read_manifest
from vde.workspace import Workspace, browse


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path / "project")
    w.update_settings({"use_ai": False})  # CPU only in tests: no image model
    return w


def add_footage(ws, name="film", licensed=True):
    d = ws.footage_dir()
    a = make_video(d / "parts" / f"{name}_a.mp4", "testsrc2", 3, vf="crop=320:176:0:64,scale=320:240,setsar=1")
    b = make_video(d / "parts" / f"{name}_b.mp4", "mandelbrot", 3)
    v = concat(d / f"{name}.mp4", [a, b])
    for p in (a, b):
        p.unlink()
    (d / "parts").rmdir()
    if licensed:
        license_for(v, "CC0-1.0")
    return v


def wait(ws, timeout=180):
    t = time.time()
    while ws.jobs.busy():
        assert time.time() - t < timeout, "task did not finish"
        time.sleep(0.2)
    job = ws.jobs.status()
    assert job["state"] == "done", job["error"]
    return job


# ---------- settings, footage, folders ----------

def test_settings_merge_and_validation(ws):
    s = ws.update_settings({"export": {"profile": "ltx"}, "clip_max": 8})
    assert s["export"]["profile"] == "ltx" and s["export"]["name"] == "dataset" and s["clip_max"] == 8
    with pytest.raises(ValueError):
        ws.update_settings({"export": {"profile": "nope"}})
    with pytest.raises(ValueError):
        ws.update_settings({"clip_min": 9, "clip_max": 3})


def test_footage_and_folder_license(ws):
    add_footage(ws, "mine", licensed=False)
    f = ws.footage()
    assert f["count"] == 1 and f["usable"] == 0 and f["licenses"] == {"none": 1}
    f = ws.set_folder_license("OWNED", "Me")
    assert f["usable"] == 1 and f["videos"][0]["license"] == "OWNED"
    with pytest.raises(ValueError):
        ws.set_folder_license("CC-BY-NC-4.0")


def test_browse_lists_folders_and_videos(tmp_path):
    (tmp_path / "a").mkdir(); (tmp_path / ".hidden").mkdir()
    make_video(tmp_path / "v.mp4", seconds=1)
    r = browse(str(tmp_path))
    assert [d["name"] for d in r["dirs"]] == ["a"] and r["videos_here"] == 1 and r["parent"]
    assert browse(str(tmp_path / "missing" / "deeper"))["path"] == str(tmp_path.resolve())  # nearest existing parent


# ---------- pipeline helpers used by the app ----------

def test_carry_over_keeps_human_work():
    old = [{"id": "a", "review": "accepted", "caption": "my words", "caption_edited": True},
           {"id": "b", "review": None, "caption": "AI text", "caption_source": "vlm", "align": 0.3},
           {"id": "gone", "review": "rejected"}]
    new = [{"id": "a", "review": None, "caption": "hint"}, {"id": "b", "review": None, "caption": "hint"},
           {"id": "c", "review": None, "caption": "hint"}]
    assert carry_over(old, new) == 2
    assert new[0]["review"] == "accepted" and new[0]["caption"] == "my words"
    assert new[1]["caption"] == "AI text" and new[1]["align"] == 0.3 and new[2]["caption"] == "hint"


def test_custom_export_settings(tmp_path):
    p = resolve_profile("wan21", {"fps": 12, "max_frames": 50, "width": 650, "height": 370})
    assert p["fps"] == 12 and p["max"] == 49 and p["buckets"] == [(640, 368)]  # 4N+1 frames, sides /16
    clip = make_video(tmp_path / "c.mp4", "testsrc2", 5, size="640x360")
    rows = [{"id": "c", "clip": str(clip), "source_video": "x", "license": "CC0-1.0", "author": "", "source": "",
             "caption": "x", "status": "keep", **probe(clip)}]
    export(rows, tmp_path / "ds", "wan21", {"fps": 12, "max_frames": 50, "width": 650, "height": 370})
    info = probe(tmp_path / "ds" / "videos" / "c.mp4")
    assert (info["fps"], info["frames"], info["width"], info["height"]) == (12, 49, 640, 368)


# ---------- jobs ----------

def test_process_job_then_reprocess_keeps_reviews(ws):
    add_footage(ws)
    wait_job = ws.job("process", {})
    assert wait_job["state"] == "running"
    with pytest.raises(RuntimeError):
        ws.job("process", {})  # one task at a time
    job = wait(ws)
    assert job["result"]["clips"] == 2 and job["total"] == 1
    rows = read_manifest(ws.manifest)
    rows[0]["review"] = "accepted"
    from vde.util import write_manifest
    write_manifest(ws.manifest, rows)
    ws.update_settings({"clip_max": 9})
    ws.job("process", {})
    assert wait(ws)["result"]["kept_reviews"] == 1
    assert read_manifest(ws.manifest)[0]["review"] == "accepted"


def test_failed_job_reports_a_readable_error(ws):
    ws.job("process", {})  # no footage
    while ws.jobs.busy():
        time.sleep(0.1)
    assert ws.jobs.status()["state"] == "failed" and "No usable videos" in ws.jobs.status()["error"]


def test_export_job_writes_summary_and_changes(ws):
    add_footage(ws)
    ws.job("process", {}); wait(ws)
    ws.job("export", {"name": "first"})
    r = wait(ws)["result"]
    assert r["clips"] >= 1 and r["changes"] is None
    assert (ws.datasets_dir / "first" / "TRAINING_CONTENT_SUMMARY.md").exists()
    ws.job("export", {"name": "first", "custom": {"fps": 8}})
    assert wait(ws)["result"]["changes"]["changed"]  # same clips, new frame rate -> content changed
    assert ws.datasets()[0]["name"] == "first"
    with pytest.raises(ValueError):  # refused before any task starts
        ws.job("export", {"name": "../escape"})
    assert not ws.jobs.busy()


# ---------- HTTP API ----------

@pytest.fixture
def api(ws, tmp_path):
    ui = tmp_path / "ui"; ui.mkdir(); (ui / "index.html").write_text("<app-root></app-root>")
    srv = make_server(ws, 0, ui)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    def call(path, data=None):
        req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    yield call
    srv.shutdown()


def test_api_project_settings_jobs_filters(ws, api):
    p = api("/api/project")
    assert p["run"] is None and p["footage"]["count"] == 0 and "wan21" in p["profiles"]
    assert api("/api/settings", {"default_caption": "a calm scene"})["default_caption"] == "a calm scene"
    add_footage(ws)
    assert api("/api/jobs", {"kind": "process"})["state"] == "running"
    with pytest.raises(urllib.error.HTTPError) as e:  # review edits wait while the clip list is rewritten
        api("/api/review", {"id": "x", "review": "accepted"})
    assert e.value.code == 409
    wait(ws)
    assert api("/api/jobs")["state"] == "done" and api("/api/project")["run"]["clips"] == 2
    strict = api("/api/filters/preview", {"thresholds": {"min_sharpness": 1e9}})
    assert strict["kept"] == 0 and strict["reasons"]["blurry"] == 2
    assert api("/api/project")["run"]["kept"] >= 1  # preview saved nothing
    api("/api/filters", {"thresholds": {"min_sharpness": 1e9}})
    assert api("/api/project")["run"]["kept"] == 0


def test_api_rejects_unknown_tasks_and_foreign_folders(ws, api, tmp_path):
    for body, path in (({"kind": "format_disk"}, "/api/jobs"), ({"path": str(tmp_path.parent)}, "/api/open")):
        with pytest.raises(urllib.error.HTTPError) as e:
            api(path, body)
        assert e.value.code == 400
