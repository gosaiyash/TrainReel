import pytest

from conftest import make_video
from vde.caption import caption_rows, clean, merge
from vde.score import sample_frames


class FakeCaptioner:
    def __init__(self):
        self.calls = []

    def caption(self, frames):
        self.calls.append(len(frames))
        return f"Seen {len(self.calls)}."


def rows_for(tmp_path):
    clip = str(make_video(tmp_path / "c.mp4", "testsrc2", 2))
    base = {"clip": clip, "caption": "animals in a park", "review": None}
    return [{**base, "id": "keep", "status": "keep"},
            {**base, "id": "drop", "status": "drop"},
            {**base, "id": "override", "status": "drop", "review": "accepted"},
            {**base, "id": "edited", "status": "keep", "caption": "my words", "caption_edited": True}]


def test_captions_only_exportable_and_never_human_edits(tmp_path):
    rows, cap = rows_for(tmp_path), FakeCaptioner()
    caption_rows(rows, cap)
    by = {r["id"]: r for r in rows}
    assert by["keep"]["caption"] == "Animals in a park. Seen 1." and by["keep"]["caption_source"] == "vlm"
    assert by["keep"]["caption_vlm"] == "Seen 1."  # what realign checks against the frames
    assert by["override"]["caption_source"] == "vlm"
    assert by["drop"]["caption"] == "animals in a park" and "caption_source" not in by["drop"]
    assert by["edited"]["caption"] == "my words"
    assert by["keep"]["caption_hint"] == "animals in a park" and cap.calls == [6, 6]


def test_all_flag_and_hint_is_kept_on_rerun(tmp_path):
    rows, cap = rows_for(tmp_path), FakeCaptioner()
    caption_rows(rows, cap, only_exportable=False)
    caption_rows(rows, cap, only_exportable=False)  # second run: hint is still the original sidecar text
    assert len(cap.calls) == 6  # 3 rows x 2 runs; the human-edited row is skipped
    assert all(r["caption_hint"] == "animals in a park" for r in rows if r["id"] != "edited")
    assert rows[0]["caption"] == "Animals in a park. Seen 4."  # hint not stacked twice


@pytest.mark.parametrize("raw,want", [
    ("Caption: A squirrel eats a nut.", "A squirrel eats a nut."),
    ('"A red screen."', "A red screen."),
    ("  A dog\nruns   on sand. ", "A dog runs on sand."),
    ("One. Two. Three. Four.", "One. Two. Three."),  # at most 3 sentences
])
def test_clean(raw, want):
    assert clean(raw) == want


def test_merge():
    assert merge("a timelapse of Tokyo.", "Cars drive.") == "A timelapse of Tokyo. Cars drive."
    assert merge("", "Cars drive.") == "Cars drive."


@pytest.mark.gpu
def test_real_vlm_sees_color(tmp_path):
    from vde.caption import Captioner
    frames = sample_frames(make_video(tmp_path / "red.mp4", "color=c=red", 1), 4)
    text = Captioner().caption(frames)
    assert "red" in text.lower(), text


def test_realign_checks_vlm_sentence_only(tmp_path):
    from vde.caption import realign

    class FakeClip:
        def score(self, frames, caption):
            self.seen = caption
            return {"align": 0.3, "aesthetic": 5.0}, None

    clip_path = str(make_video(tmp_path / "c.mp4", seconds=1))
    rows = [{"clip": clip_path, "caption": "Green River in Kanaskat Park. A river.", "caption_vlm": "A river."}]
    fake = FakeClip()
    realign(rows, fake)
    assert fake.seen == "A river." and rows[0]["align"] == 0.3
