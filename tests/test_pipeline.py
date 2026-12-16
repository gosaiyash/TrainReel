from conftest import concat, license_for, make_video
from vde.pipeline import apply_filters, estimate_raw_needed, run
from vde.util import read_manifest


def row(**kw):
    base = {"sharpness": 100, "motion": 0.05, "brightness": 0.5, "aesthetic": 6.0, "align": 0.3, "dup_of": None}
    return {**base, **kw}


def test_filters_set_reasons():
    rows = apply_filters([row(), row(sharpness=5), row(motion=0.0), row(dup_of="x"),
                          row(aesthetic=3.0), row(align=0.1)])
    assert [r["status"] for r in rows] == ["keep", "drop", "drop", "drop", "drop", "keep"]
    assert rows[1]["reasons"] == ["blurry"] and rows[2]["reasons"] == ["static"]
    assert rows[5]["needs_review"] and not rows[0]["needs_review"]


def test_refilter_without_rerun():
    rows = apply_filters([row(sharpness=40)])
    assert rows[0]["status"] == "keep"
    assert apply_filters(rows, {"min_sharpness": 50})[0]["status"] == "drop"


def test_estimate():
    rows = [{"status": "keep"}] * 3 + [{"status": "drop"}] * 7
    est = estimate_raw_needed(rows, sources=2, target_clips=30)
    assert est["keep_rate"] == 0.3 and est["kept_per_video"] == 1.5 and est["raw_videos_needed"] == 20


def test_run_cpu_only(tmp_path):
    src = tmp_path / "in"
    # testsrc2 has a burned-in timecode top-left: crop it off so this clip is clean and kept
    a = make_video(tmp_path / "p" / "a.mp4", "testsrc2", 3, vf="crop=320:176:0:64,scale=320:240,setsar=1")
    b = make_video(tmp_path / "p" / "b.mp4", "color=c=blue", 3)  # static -> dropped
    v = concat(src / "film.mp4", [a, b])
    license_for(v, "CC0-1.0")
    (src / "film.txt").write_text("a colorful test pattern")
    make_video(src / "nolicense.mp4", seconds=2)

    rows = run(src, tmp_path / "out", use_clip=False)

    assert len(rows) == 2
    assert [r["status"] for r in rows] == ["keep", "drop"]
    assert rows[0]["reasons"] == [] and "static" in rows[1]["reasons"]  # a flat color is also "blurry"
    assert rows[0]["caption"] == "a colorful test pattern" and rows[0]["license"] == "CC0-1.0"
    assert read_manifest(tmp_path / "out" / "manifest.jsonl") == rows
    assert read_manifest(tmp_path / "out" / "rejected.jsonl")[0]["reason"] == "license_unknown"


def test_saved_filters_hold_only_own_choices(tmp_path):
    import json
    from vde.pipeline import DEFAULTS, save_filters
    f = tmp_path / "filters.json"
    save_filters(f, {**DEFAULTS, "min_aesthetic": 5.5})
    assert json.loads(f.read_text()) == {"min_aesthetic": 5.5}  # defaults are not frozen into the file
    save_filters(f, None)
    assert json.loads(f.read_text()) == {}
