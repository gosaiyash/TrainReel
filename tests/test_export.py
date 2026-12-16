import pytest

from conftest import make_video
from vde.export import PROFILES, export, frame_count, pick_bucket, selected
from vde.util import probe


@pytest.mark.parametrize("dur,fps,mult,lo,hi,want", [
    (6.0, 16, 4, 17, 81, 81),    # long clip: capped at max
    (3.0, 16, 4, 17, 81, 45),    # 3 s * 16 = 48 -> 47 avail -> 45 (4*11+1)
    (0.5, 16, 4, 17, 81, None),  # too short
    (3.0, 24, 8, 17, 121, 65),   # LTX 8N+1
    (5.0, 8, 8, 49, 49, None),   # cogvideox needs 49 frames at 8 fps = 6.1 s
    (7.0, 8, 8, 49, 49, 49),
])
def test_frame_count(dur, fps, mult, lo, hi, want):
    got = frame_count(dur, fps, mult, lo, hi)
    assert got == want
    if got:
        assert (got - 1) % mult == 0


def test_pick_bucket():
    b = PROFILES["wan21"]["buckets"]
    assert pick_bucket(1920, 1080, b) == (832, 480)
    assert pick_bucket(1080, 1920, b) == (480, 832)
    assert pick_bucket(500, 500, b) == (624, 624)
    assert pick_bucket(330, 250, None) == (320, 240)


def test_selected_respects_review():
    rows = [{"status": "keep"}, {"status": "drop"}, {"status": "keep", "review": "rejected"},
            {"status": "keep", "needs_review": True}, {"status": "keep", "needs_review": True, "review": "accepted"},
            {"status": "drop", "review": "accepted"}]  # human override of a filter drop
    assert selected(rows) == [rows[0], rows[4], rows[5]]


@pytest.mark.parametrize("profile", ["wan21", "ltx", "generic"])
def test_export_outputs(tmp_path, profile):
    clip = make_video(tmp_path / "c.mp4", "testsrc2", 4, fps=30, size="640x360")
    rows = [{"id": "c", "clip": str(clip), "source_video": "film.mp4", "license": "CC-BY-4.0",
             "author": "Jane", "source": "https://example.org", "caption": "a test pattern",
             "status": "keep", **probe(clip)}]
    out = tmp_path / "ds"
    done = export(rows, out, profile)

    assert len(done) == 1
    info = probe(out / "videos" / "c.mp4")
    p = PROFILES[profile]
    assert info["frames"] == done[0]["frames_out"] and (info["frames"] - 1) % p["mult"] == 0
    assert (info["width"], info["height"]) == done[0]["size_out"]
    assert info["fps"] == (p["fps"] or 30)
    assert (out / "videos" / "c.txt").read_text() == "a test pattern"
    assert (out / "videos.txt").read_text() == "videos/c.mp4\n"
    assert (out / "prompts.txt").read_text() == "a test pattern\n"
    assert "CC-BY-4.0" in (out / "ATTRIBUTION.md").read_text()
    import tomllib
    toml = tomllib.loads((out / "dataset.toml").read_text())
    assert toml["datasets"][0]["target_frames"] == [done[0]["frames_out"]]


def test_attribution_notes_share_alike(tmp_path):
    clip = make_video(tmp_path / "c.mp4", "testsrc2", 4, size="640x360")
    row = {"id": "c", "clip": str(clip), "source_video": "x.webm", "author": "Jane", "source": "s",
           "caption": "x", "status": "keep", **probe(clip)}
    export([{**row, "license": "CC-BY-4.0"}], tmp_path / "a")
    export([{**row, "license": "CC-BY-SA-3.0"}], tmp_path / "b")
    assert "share-alike" not in (tmp_path / "a" / "ATTRIBUTION.md").read_text()
    assert "share-alike material (CC-BY-SA-3.0)" in (tmp_path / "b" / "ATTRIBUTION.md").read_text()
