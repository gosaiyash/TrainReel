import pytest

from conftest import concat, license_for, make_video
from vde.bench import bench


@pytest.mark.gpu
def test_bench_writes_report(tmp_path):
    parts = [make_video(tmp_path / "p" / f"{i}.mp4", s, 3) for i, s in enumerate(["testsrc2", "mandelbrot"])]
    license_for(concat(tmp_path / "in" / "v.mp4", parts), "OWNED")

    r = bench(tmp_path / "in", tmp_path / "out")

    assert r["clips"] == 2 and r["clips_per_hour"] > 0
    assert 0 < r["peak_vram_mb"] < 6144  # fits the 6 GB card
    assert {"ingest", "load_clip", "split", "score", "clip"} <= set(r["stages"])
    md = (tmp_path / "out" / "BENCHMARK.md").read_text()
    assert "Peak VRAM" in md and "GTX 1060" in md
