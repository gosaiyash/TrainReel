from conftest import make_video
from vde.score import cheap_scores, motion_score, sample_frames


def test_sharpness_ignores_resolution(tmp_path):
    # Same picture at 1080p and downscaled to 640x360: the score should barely change.
    big = make_video(tmp_path / "b.mp4", "testsrc", 1, size="1920x1080")
    small = make_video(tmp_path / "s.mp4", "testsrc", 1, size="1920x1080", vf="scale=640:360:flags=area")
    s1, s2 = (cheap_scores(sample_frames(v))["sharpness"] for v in (small, big))
    assert abs(s1 - s2) / s1 < 0.35


def test_blur_lowers_sharpness(tmp_path):
    sharp = make_video(tmp_path / "sharp.mp4", "testsrc", 2)
    blurry = make_video(tmp_path / "blur.mp4", "testsrc", 2, vf="gblur=sigma=6")
    s1 = cheap_scores(sample_frames(sharp))["sharpness"]
    s2 = cheap_scores(sample_frames(blurry))["sharpness"]
    assert s2 < s1 / 5


def test_static_has_no_motion(tmp_path):
    static = make_video(tmp_path / "red.mp4", "color=c=red", 2)
    moving = make_video(tmp_path / "moving.mp4", "testsrc2", 2)
    assert motion_score(static) < 0.001
    assert motion_score(moving) > 0.005


def test_motion_is_per_frame_not_per_scene(tmp_path):
    # A slow pan: each frame moves 1 px, but over 2 s the picture changes a lot.
    pan = make_video(tmp_path / "pan.mp4", "testsrc", 2, size="640x360", vf="crop=320:240:t*30:0")
    fast = make_video(tmp_path / "fast.mp4", "testsrc", 2, size="640x360", vf="crop=320:240:mod(n*40\\,300):0")
    assert motion_score(pan) < motion_score(fast)


def test_brightness(tmp_path):
    black = make_video(tmp_path / "black.mp4", "color=c=black", 1)
    white = make_video(tmp_path / "white.mp4", "color=c=white", 1)
    assert cheap_scores(sample_frames(black))["brightness"] < 0.1
    assert cheap_scores(sample_frames(white))["brightness"] > 0.9


def test_sample_frames_count(tmp_path):
    v = make_video(tmp_path / "v.mp4", seconds=2)
    frames = sample_frames(v, 8)
    assert len(frames) == 8 and frames[0].shape == (240, 320, 3)
