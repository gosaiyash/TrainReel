import numpy as np
import pytest

from conftest import make_video
from vde.clipmodel import find_duplicates
from vde.score import sample_frames


def test_find_duplicates_math():
    a = np.array([1.0, 0, 0]); b = np.array([0, 1.0, 0])
    near_a = np.array([0.99, 0.141, 0]); near_a /= np.linalg.norm(near_a)
    assert find_duplicates(np.stack([a, b, near_a, a])) == {2: 0, 3: 0}


@pytest.fixture(scope="module")
def clip():
    from vde.clipmodel import Clip
    return Clip()


@pytest.mark.gpu
def test_alignment_ranks_right_caption(clip, tmp_path):
    frames = sample_frames(make_video(tmp_path / "red.mp4", "color=c=red", 1), 4)
    good, _ = clip.score(frames, "a plain red screen")
    bad, _ = clip.score(frames, "a dog running on a beach")
    assert good["align"] > bad["align"]


@pytest.mark.gpu
def test_aesthetic_range_and_dedup(clip, tmp_path):
    v1 = sample_frames(make_video(tmp_path / "a.mp4", "testsrc", 1), 4)
    v2 = sample_frames(make_video(tmp_path / "b.mp4", "mandelbrot", 1), 4)
    s1, e1 = clip.score(v1, "")
    _, e2 = clip.score(v2, "")
    _, e1_copy = clip.score(v1, "")
    assert 0 < s1["aesthetic"] < 10 and s1["align"] is None
    assert find_duplicates(np.stack([e1, e2, e1_copy])) == {2: 0}
