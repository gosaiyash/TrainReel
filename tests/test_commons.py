"""Commons fetcher, fully offline: the API and downloads are faked."""
import hashlib
import json

import pytest

import vde.commons as commons
from vde.commons import caption_hint, candidate, fetch
from vde.ingest import ingest

F = commons.DEFAULT_FILTERS


def page(name, lic="CC BY-SA 3.0", dur=20, mb=10, w=1280, h=720, mime="video/webm", data=b"video-bytes"):
    return {"title": f"File:{name}", "imageinfo": [{
        "mime": mime, "duration": dur, "size": int(mb * 2**20), "width": w, "height": h,
        "url": f"https://upload.example/{name}", "sha1": hashlib.sha1(data).hexdigest(),
        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{name}",
        "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a href='x'>Jane &amp; Co</a>"},
                        "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/3.0"}}}]}


@pytest.mark.parametrize("title,want", [
    ("File:Steelhead_Timelapse_(15363984932).webm", "Steelhead Timelapse"),
    ("File:Timelapse of high-rise buildings in Tokyo.webm", "Timelapse of high-rise buildings in Tokyo"),
    ("File:VID 20190101 123456.webm", ""),            # camera file name: no useful hint
    ("File:Dog running on beach 2019-05-03.ogv", "Dog running on beach"),
    ("File:NASA - Measuring Mars' Ancient Ocean WH8kHncLZwM.webm", "NASA - Measuring Mars' Ancient Ocean"),
    ("File:Video Codec Test riverbed 1080p25.y4m.webm", "Video Codec Test riverbed"),
])
def test_caption_hint(title, want):
    assert caption_hint(title) == want


@pytest.mark.parametrize("kw,reason", [
    ({}, "ok"), ({"lic": "CC BY 2.0"}, "ok"), ({"lic": "CC BY-NC 4.0"}, "license_unknown"),
    ({"lic": "GFDL"}, "license_unknown"), ({"dur": 2}, "duration"), ({"dur": 900}, "duration"),
    ({"mb": 500}, "too_big"), ({"w": 640, "h": 360}, "low_resolution"), ({"mime": "image/jpeg"}, "not_video"),
])
def test_candidate_filters(kw, reason):
    c, why = candidate(page("a.webm", **kw), F)
    assert why == reason and (c is not None) == (reason == "ok")


def test_candidate_fields():
    c, _ = candidate(page("a.webm"), F)
    assert c["license"] == "CC-BY-SA-3.0" and c["author"] == "Jane & Co" and c["size_mb"] == 10


@pytest.fixture
def fake_commons(monkeypatch):
    pages = {"Category:Waterfalls": [page("fall_one.webm"), page("fall_two.webm", lic="CC0"),
                                     page("nc.webm", lic="CC BY-NC 4.0")],
             "Category:Small waterfalls": [page("fall_one.webm"), page("tiny.webm", mb=1)]}
    subcats = {"Category:Waterfalls": [{"title": "Category:Small waterfalls"}]}
    calls = {"downloads": 0}

    def api(**q):
        if q.get("list") == "categorymembers":
            return {"query": {"categorymembers": subcats.get(q["cmtitle"], [])}}
        return {"query": {"pages": pages.get(q.get("gcmtitle"), [])}}

    def get(url, tries=5):
        calls["downloads"] += 1
        return b"broken" if "fall_two" in url else b"video-bytes"  # fall_two fails its checksum

    monkeypatch.setattr(commons, "api", api)
    monkeypatch.setattr(commons, "get", get)
    return calls


def test_dry_run_downloads_nothing(fake_commons, tmp_path):
    r = fetch(tmp_path / "out", ["Waterfalls"], dry_run=True, pause=0)
    assert r["found"] == 4  # fall_one appears in both categories: counted once
    assert r["chosen"] == 3 and r["skipped"] == {"license_unknown": 1}
    assert fake_commons["downloads"] == 0 and not (tmp_path / "out").exists()


def test_fetch_writes_sidecars_verifies_checksum_and_resumes(fake_commons, tmp_path):
    out = tmp_path / "out"
    r = fetch(out, ["Waterfalls"], pause=0)
    assert [f["title"] for f in r["failed"]] == ["File:fall_two.webm"]          # bad checksum
    assert not (out / "fall_two.webm").exists()                                # nothing written for it
    lic = json.loads((out / "fall_one.license.json").read_text())
    assert lic["license"] == "CC-BY-SA-3.0" and lic["sha1"] and lic["author"] == "Jane & Co"
    assert (out / "fall_one.txt").read_text() == "fall one"
    accepted, rejected = ingest(out)                                           # the license gate accepts them
    assert {a["license"] for a in accepted} == {"CC-BY-SA-3.0"} and not rejected

    before = fake_commons["downloads"]
    fetch(out, ["Waterfalls"], pause=0)                                        # re-run: only the failed one retried
    assert fake_commons["downloads"] - before == 1


def test_budget_limits(fake_commons, tmp_path):
    r = fetch(tmp_path / "o", ["Waterfalls"], max_total_mb=15, dry_run=True, pause=0)
    assert r["chosen"] == 2 and r["chosen_mb"] == 11.0 and r["skipped"]["over_budget"] == 1
    assert fetch(tmp_path / "o", ["Waterfalls"], max_videos=1, dry_run=True, pause=0)["chosen"] == 1


def test_hand_written_caption_is_kept(fake_commons, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    (out / "fall_one.txt").write_text("my own caption")
    fetch(out, ["Waterfalls"], pause=0)
    assert (out / "fall_one.txt").read_text() == "my own caption"
