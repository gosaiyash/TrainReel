from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import make_video
from vde.checks import TextDetector, sideways_score
from vde.pipeline import DEFAULTS, apply_filters

IMG = Path(__file__).parent / "data" / "malaga_cc0.jpg"


def frames(n=4):
    f = cv2.cvtColor(cv2.imread(str(IMG)), cv2.COLOR_BGR2RGB)
    return [f.copy() for _ in range(n)]


def with_text(fs, moving=False):
    out = []
    for i, f in enumerate(fs):
        x = 40 + (i * 110 if moving else 0)  # moving text = like a sign passing by, not an overlay
        y = 240 - (i * 60 if moving else 0)
        cv2.putText(f, "SUBSCRIBE NOW", (x % 300, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        out.append(f)
    return out


@pytest.fixture(scope="module")
def detector():
    return TextDetector()


def test_no_text_on_clean_frame(detector):
    assert detector.text_overlay(frames()) < DEFAULTS["max_text_overlay"]


def test_burned_in_text_detected(detector):
    assert detector.text_overlay(with_text(frames())) > DEFAULTS["max_text_overlay"]


def test_moving_text_is_not_an_overlay(detector):
    assert detector.text_overlay(with_text(frames(), moving=True)) < DEFAULTS["max_text_overlay"]


def test_text_like_blobs_are_not_text_lines():
    from vde.checks import TextDetector as T
    assert T._is_text_line([[0, 0], [200, 0], [200, 30], [0, 30]], 400)       # a subtitle line
    assert not T._is_text_line([[0, 0], [120, 0], [120, 100], [0, 100]], 400)  # a square blob (dog, rock)
    assert not T._is_text_line([[0, 0], [400, 0], [400, 80], [0, 80]], 400)    # too tall for a text line


def test_filters_use_new_scores():
    base = {"sharpness": 100, "motion": 0.05, "brightness": 0.5, "aesthetic": 6.0, "align": 0.3, "dup_of": None}
    rows = apply_filters([{**base, "sideways": 0.7, "text_overlay": 0.0},
                          {**base, "sideways": 0.0, "text_overlay": 0.04},
                          {**base}])  # old manifest row without the new scores: no new reasons
    assert [r["reasons"] for r in rows] == [["sideways"], ["burned_in_text"], []]


@pytest.fixture(scope="module")
def clip():
    from vde.clipmodel import Clip
    return Clip()


@pytest.mark.gpu
def test_sideways(clip):
    up = frames()
    side = [np.ascontiguousarray(np.rot90(f)) for f in up]
    up_s, side_s = sideways_score(clip, up), sideways_score(clip, side)
    assert up_s < DEFAULTS["max_sideways"] and side_s > up_s + 0.2  # turning it makes it clearly less upright


def test_rescore_fills_scores_and_keeps_review(tmp_path):
    from vde.cli import main
    from vde.util import read_manifest, write_manifest
    clip_path = make_video(tmp_path / "c.mp4", "testsrc2", 2)
    m = tmp_path / "manifest.jsonl"
    write_manifest(m, [{"id": "c", "clip": str(clip_path), "sharpness": 100, "motion": 0.05, "brightness": 0.5,
                        "aesthetic": None, "align": None, "dup_of": None, "review": "accepted"}])
    main(["rescore", str(m), "--no-clip"])
    row = read_manifest(m)[0]
    assert isinstance(row["text_overlay"], float) and row["sideways"] is None and row["review"] == "accepted"


def test_ffmpeg_timecode_is_burned_in_text(detector, tmp_path):
    from vde.score import sample_frames
    assert detector.text_overlay(sample_frames(make_video(tmp_path / "t.mp4", "testsrc2", 2), 4)) > 0.003
