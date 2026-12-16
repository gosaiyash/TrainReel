"""End to end through the real CLI: footage folder -> manifest -> filter -> estimate -> export."""
import tomllib

import pytest

from conftest import concat, license_for, make_video
from vde.cli import main
from vde.export import selected
from vde.util import probe, read_manifest


def build_footage(tmp_path):
    src = tmp_path / "footage"
    parts = [make_video(tmp_path / "p" / f"{n}.mp4", s, 6) for n, s in
             [("a", "testsrc2"), ("b", "mandelbrot"), ("c", "color=c=green")]]
    film = concat(src / "film.mp4", parts)
    license_for(film, "CC-BY-4.0")
    (src / "film.txt").write_text("an abstract animated pattern")
    make_video(src / "stolen.mp4", "testsrc2", 3)  # no license -> must never reach the dataset
    return src


@pytest.mark.parametrize("use_clip", [False, pytest.param(True, marks=pytest.mark.gpu)])
def test_end_to_end(tmp_path, capsys, use_clip):
    src, out, ds = build_footage(tmp_path), tmp_path / "run", tmp_path / "dataset"

    main(["run", str(src), str(out)] + ([] if use_clip else ["--no-clip"]))
    rows = read_manifest(out / "manifest.jsonl")
    assert len(rows) == 3 and all("stolen" not in r["source_video"] for r in rows)
    assert rows[2]["status"] == "drop"  # flat green scene
    if use_clip:
        assert all(r["aesthetic"] is not None and r["align"] is not None for r in rows)

    main(["filter", str(out / "manifest.jsonl"), "--min-sharpness", "1e9"])
    assert all(r["status"] == "drop" for r in read_manifest(out / "manifest.jsonl"))
    main(["filter", str(out / "manifest.jsonl")])  # back to defaults
    rows = read_manifest(out / "manifest.jsonl")
    for r in rows:  # a reviewer accepts everything kept (flagged clips need this to export)
        if r["status"] == "keep":
            r["review"] = "accepted"
    from vde.util import write_manifest
    write_manifest(out / "manifest.jsonl", rows)
    kept = len(selected(rows))

    main(["estimate", str(out / "manifest.jsonl"), "--target", "10"])
    assert '"raw_videos_needed"' in capsys.readouterr().out

    main(["export", str(out / "manifest.jsonl"), str(ds), "--profile", "wan21"])
    mp4s = sorted((ds / "videos").glob("*.mp4"))
    assert len(mp4s) == kept >= 1
    for m in mp4s:
        info = probe(m)
        assert info["fps"] == 16 and (info["frames"] - 1) % 4 == 0 and info["frames"] == 81
        assert m.with_suffix(".txt").read_text() == "an abstract animated pattern"
    assert tomllib.loads((ds / "dataset.toml").read_text())["datasets"][0]["target_frames"] == [81]
    assert "stolen" not in (ds / "ATTRIBUTION.md").read_text()
