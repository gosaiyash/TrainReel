"""Shot detection (S1): scoring maths, and the real splitter on a dissolve."""
import subprocess

import pytest

import vde.split as split
from conftest import make_video
from vde.shoteval import score, segment_quality

TRUTH = [{"duration": 12.0, "transitions": [{"kind": "cut", "start": 4.0, "end": 4.033},
                                            {"kind": "dissolve", "start": 8.0, "end": 9.0}]}]


def test_score_counts_hits_and_false_cuts():
    r = score(TRUTH, [[4.1, 8.5, 6.0]])  # both found, plus one cut inside a shot
    assert r["recall"] == 1.0 and r["false_cuts"] == 1 and r["precision"] == round(2 / 3, 3)
    assert score(TRUTH, [[4.0]])["recall_dissolve"] == 0.0


def test_segment_quality_montage_blend_and_footage():
    clean = [(0, 4.0), (4.033, 8.0), (9.0, 12.0)]
    assert segment_quality(TRUTH, [clean]) == {"clips": 3, "montage_pct": 0.0, "blended_edge_pct": 0.0,
                                               "footage_kept_pct": 100.0}
    r = segment_quality(TRUTH, [[(0, 6.0), (6.5, 8.5), (9.0, 12.0)]])  # 1st spans the cut, 2nd ends mid-dissolve
    assert r["montage_pct"] == 33.3 and r["blended_edge_pct"] == 33.3


def _dissolve_video(tmp_path):
    a = make_video(tmp_path / "a.mp4", "testsrc2", 4)
    b = make_video(tmp_path / "b.mp4", "mandelbrot", 4)
    out = tmp_path / "dissolve.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(a), "-i", str(b), "-filter_complex",
                    "[0:v][1:v]xfade=transition=fade:duration=1:offset=3,format=yuv420p[v]", "-map", "[v]",
                    str(out)], check=True)
    return out  # dissolve from 3.0 to 4.0 s


def test_splitter_keeps_dissolve_out_of_clips(tmp_path):
    scenes = split.find_scenes(_dissolve_video(tmp_path))
    assert len(scenes) == 2
    assert scenes[0][1] <= 3.07 and scenes[1][0] >= 3.93  # no clip contains blended frames


def test_fallback_without_transnet(tmp_path, monkeypatch, two_scene_video):
    def no_transnet(video):
        raise ImportError("transnetv2_pytorch not installed")
    monkeypatch.setattr(split, "_scenes_transnet", no_transnet)
    assert len(split.find_scenes(two_scene_video)) == 2  # PySceneDetect ContentDetector
