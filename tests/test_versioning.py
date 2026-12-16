import hashlib
import json

from conftest import license_for, make_video
from vde.export import export
from vde.pipeline import run
from vde.util import probe, read_manifest, sha256
from vde.versioning import diff, load_dataset


def clip_row(tmp_path, cid, src="testsrc2", caption="a test pattern"):
    clip = make_video(tmp_path / "clips" / f"{cid}.mp4", src, 4, size="640x360")
    return {"id": cid, "clip": str(clip), "source_video": "film.mp4", "source_sha256": "abc",
            "license": "CC0-1.0", "author": "A", "source": "https://commons.wikimedia.org/wiki/File:x.webm",
            "caption": caption, "status": "keep", **probe(clip)}


def test_sha256_matches_hashlib(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"hello" * 100_000)
    assert sha256(f) == hashlib.sha256(f.read_bytes()).hexdigest()


def test_manifest_has_source_checksum(tmp_path):
    v = make_video(tmp_path / "in" / "v.mp4", "testsrc2", 3)
    license_for(v)
    rows = run(tmp_path / "in", tmp_path / "out", use_clip=False)
    assert rows and all(r["source_sha256"] == sha256(v) for r in rows)


def test_dataset_jsonl_checksums_and_stable_version(tmp_path):
    rows = [clip_row(tmp_path, "a"), clip_row(tmp_path, "b", "mandelbrot")]
    export(rows, tmp_path / "d1")
    export(rows, tmp_path / "d2")
    d1, d2 = load_dataset(tmp_path / "d1"), load_dataset(tmp_path / "d2")
    for item in d1["clips"]:
        assert item["sha256"] == sha256(tmp_path / "d1" / item["file"])
        assert item["source_sha256"] == "abc"
    assert d1["version"] == d2["version"] and len(d1["version"]) == 12
    assert (tmp_path / "d1" / "VERSION").read_text().strip() == d1["version"]


def test_caption_edit_changes_version_and_diff(tmp_path):
    a, b, c = clip_row(tmp_path, "a"), clip_row(tmp_path, "b", "mandelbrot"), clip_row(tmp_path, "c", "testsrc")
    export([a, b], tmp_path / "old")
    export([{**a, "caption": "a new caption"}, c], tmp_path / "new")  # a edited, b removed, c added

    d = diff(tmp_path / "old", tmp_path / "new")

    assert d["version_old"] != d["version_new"]
    assert d["added"] == ["c"] and d["removed"] == ["b"]
    assert d["changed"] == [{"id": "a", "what": ["caption"]}]


def test_reexport_removes_stale_files(tmp_path):
    a, b = clip_row(tmp_path, "a"), clip_row(tmp_path, "b", "mandelbrot")
    out = tmp_path / "ds"
    export([a, b], out)
    export([a, {**b, "review": "rejected"}], out)  # b rejected after the first export
    assert sorted(p.name for p in (out / "videos").iterdir()) == ["a.mp4", "a.txt"]
    assert [x["id"] for x in load_dataset(out)["clips"]] == ["a"]


def test_cli_diff(tmp_path, capsys):
    from vde.cli import main
    a = clip_row(tmp_path, "a")
    export([a], tmp_path / "old"); export([], tmp_path / "new")
    main(["diff", str(tmp_path / "old"), str(tmp_path / "new")])
    assert json.loads(capsys.readouterr().out)["removed"] == ["a"]
