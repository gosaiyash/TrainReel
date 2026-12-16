import json

from conftest import make_video
from vde.export import export
from vde.summary import write_summary
from vde.util import probe, write_manifest


def test_summary_content(tmp_path):
    def row(cid, src, lic, source, **kw):
        clip = make_video(tmp_path / "clips" / f"{cid}.mp4", src, 4, size="640x360")
        return {"id": cid, "clip": str(clip), "source_video": f"{cid[0]}.webm", "source_sha256": cid[0] * 8,
                "license": lic, "author": "A", "source": source, "caption": "two words",
                "status": "keep", "reasons": [], "review": None, **probe(clip), **kw}

    commons = "https://commons.wikimedia.org/wiki/File:x.webm"
    rows = [row("a1", "testsrc2", "CC0-1.0", commons, caption_source="vlm"),
            row("a2", "mandelbrot", "CC0-1.0", commons),
            row("b1", "testsrc", "OWNED", ""),
            row("c1", "testsrc2", "CC-BY-4.0", commons, status="drop", reasons=["low_aesthetic"]),
            row("c2", "testsrc2", "CC-BY-4.0", commons, status="drop", reasons=["duplicate"], review="accepted"),
            row("d1", "testsrc2", "CC-BY-4.0", commons, review="rejected")]
    run_dir = tmp_path / "run"
    write_manifest(run_dir / "manifest.jsonl", rows)
    write_manifest(run_dir / "rejected.jsonl", [{"path": "x.mp4", "reason": "license_unknown", "license": "CC-BY-NC-4.0"}])
    (run_dir / "filters.json").write_text(json.dumps({"min_aesthetic": 4.5}))
    export(rows, tmp_path / "ds")  # exports a1, a2, b1, c2 (human override)

    md = write_summary(run_dir / "manifest.jsonl", tmp_path / "ds").read_text(encoding="utf-8")

    assert "not legal advice" in md.lower()
    assert "| Video | 4 clips" in md and "| Text | 4 captions" in md
    assert "| commons.wikimedia.org | 3 | 75.0% |" in md
    assert "| Own / local footage | 1 | 25.0% |" in md
    assert "| CC0-1.0 | 2 | 50.0% |" in md and "| CC-BY-4.0 | 1 | 25.0% |" in md
    assert "1 file rejected by the license gate" in md
    assert "low_aesthetic: 1" in md and "duplicate: 1" in md
    assert "min_aesthetic = 4.5" in md and "burned-in text" in md
    assert "1 rejected, 1 accepted (1 overriding a filter drop)" in md
    assert "1 written per clip by a local vision-language model" in md and "3 taken from a caption file" in md
    assert (tmp_path / "ds" / "VERSION").read_text().strip() in md
