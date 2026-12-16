import json

from conftest import license_for, make_video
from vde.ingest import ingest
from vde.split import pieces, split_video
from vde.util import probe


def test_license_gate(tmp_path):
    ok = make_video(tmp_path / "ok.mp4", seconds=1)
    license_for(ok, "CC-BY-4.0")
    bad = make_video(tmp_path / "bad.mp4", seconds=1)
    license_for(bad, "CC-BY-NC-4.0")  # non-commercial: not allowed
    make_video(tmp_path / "none.mp4", seconds=1)  # no license at all

    accepted, rejected = ingest(tmp_path)

    assert [a["path"] for a in accepted] == [str(ok)]
    assert accepted[0]["license"] == "CC-BY-4.0"
    assert {r["path"]: r["reason"] for r in rejected} == {
        str(bad): "license_unknown", str(tmp_path / "none.mp4"): "license_unknown"}


def test_folder_license_file(tmp_path):
    make_video(tmp_path / "x.mp4", seconds=1)
    (tmp_path / "licenses.json").write_text(json.dumps({"*": {"license": "OWNED", "author": "Me"}}))
    accepted, rejected = ingest(tmp_path)
    assert len(accepted) == 1 and not rejected


def test_split_two_scenes(two_scene_video, tmp_path):
    clips = split_video(two_scene_video, tmp_path / "clips")
    assert len(clips) == 2
    for c in clips:
        assert 2.5 <= probe(c)["duration"] <= 3.5


def test_split_drops_short_and_caps_long(two_scene_video, tmp_path):
    assert split_video(two_scene_video, tmp_path / "c1", min_len=4) == []  # both scenes are 3 s
    clips = split_video(two_scene_video, tmp_path / "c2", max_len=1.5)
    assert len(clips) == 4 and all(probe(c)["duration"] <= 1.6 for c in clips)


def test_pieces_keeps_whole_long_scene():
    assert pieces(0, 25, 1, 10) == [(0, 10), (10, 20), (20, 25)]
    assert pieces(0, 20.5, 1, 10) == [(0, 10), (10, 20)]  # 0.5 s tail dropped


def test_long_scene_becomes_several_clips(tmp_path):
    v = make_video(tmp_path / "long.mp4", "testsrc2", 25)
    assert len(split_video(v, tmp_path / "c")) == 3


def test_ogv_is_converted_and_split(tmp_path):
    import subprocess
    src = make_video(tmp_path / "a.mp4", "testsrc2", 4)
    ogv = tmp_path / "a.ogv"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-c:v", "libtheora", str(ogv)], check=True)
    clips = split_video(ogv, tmp_path / "c")
    assert len(clips) == 1 and probe(clips[0])["duration"] > 3.5
