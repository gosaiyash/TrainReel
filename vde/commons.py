"""Fetch openly licensed videos from Wikimedia Commons (report items M2 + S2).

Search by category (with subcategories), filter on Commons' own metadata *before* downloading
(license, duration, size, resolution), verify every download against Commons' SHA-1, and write
`<name>.license.json` + a `<name>.txt` caption hint from the title. Re-running skips files you have.
"""
import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .ingest import ALLOWED_LICENSES

API = "https://commons.wikimedia.org/w/api.php?"
UA = {"User-Agent": "vde-dataset-builder/0.2 (open-source research tool)"}

# Commons "LicenseShortName" -> SPDX ID. Anything not listed is skipped (unknown = reject).
SPDX = {"CC0": "CC0-1.0", "Public domain": "PDM"}
for v in ("2.0", "2.5", "3.0", "4.0"):
    SPDX[f"CC BY {v}"] = f"CC-BY-{v}"
    SPDX[f"CC BY-SA {v}"] = f"CC-BY-SA-{v}"

DEFAULT_FILTERS = {"min_s": 3.0, "max_s": 300.0, "max_mb": 200.0, "min_side": 480}


def get(url: str, tries: int = 5) -> bytes:
    """GET with exponential backoff on 429 / 5xx (Commons rate-limits bursts)."""
    for n in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or n == tries - 1:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 5 * 2 ** n)


def api(**q) -> dict:
    q |= {"format": "json", "formatversion": "2"}
    return json.loads(get(API + urllib.parse.urlencode(q)))


def _query_all(**q) -> list[dict]:
    """Follow the API's 'continue' tokens and return every page."""
    pages, cont = [], {}
    while True:
        r = api(**q, **cont)
        pages += r.get("query", {}).get("pages", []) or r.get("query", {}).get("categorymembers", [])
        if "continue" not in r:
            return pages
        cont = r["continue"]


INFO = {"prop": "imageinfo", "iiprop": "url|size|sha1|mime|extmetadata",
        "iiextmetadatafilter": "LicenseShortName|Artist|LicenseUrl"}


def list_category(cat: str, depth: int = 1) -> list[dict]:
    """File pages (with imageinfo) in a category and its subcategories, `depth` levels down."""
    cat = cat if cat.startswith("Category:") else "Category:" + cat
    files = _query_all(action="query", generator="categorymembers", gcmtitle=cat, gcmtype="file",
                       gcmlimit="200", **INFO)
    if depth > 0:
        for sub in _query_all(action="query", list="categorymembers", cmtitle=cat, cmtype="subcat", cmlimit="200"):
            files += list_category(sub["title"], depth - 1)
    return files


def list_titles(titles: list[str]) -> list[dict]:
    pages = []
    for i in range(0, len(titles), 50):  # API limit: 50 titles per request
        chunk = ["File:" + t.removeprefix("File:") for t in titles[i:i + 50]]
        pages += _query_all(action="query", titles="|".join(chunk), **INFO)
    return pages


def caption_hint(title: str) -> str:
    """'File:Steelhead_Timelapse_(15363984932).webm' -> 'Steelhead Timelapse'.
    Camera-style names ('VID 20190101 123456') give '' so they don't become bad captions."""
    t = re.sub(r"\.\w{2,4}$", "", title.removeprefix("File:")).replace("_", " ")
    t = re.sub(r"\(\s*[\d\s.-]*\)", " ", t)                    # (15363984932), (2019)
    t = re.sub(r"\b(?:VID|IMG|MVI|DSC|MOV|PXL)\b", " ", t, flags=re.I)
    t = re.sub(r"\b\d[\d.-]*\b", " ", t)                       # dates, counters
    t = re.sub(r"\S*\d\S*", " ", t)                            # YouTube IDs, 1080p25.y4m, x20
    t = " ".join(t.split()).strip(" -,.")
    return t if len(re.findall(r"[A-Za-z]{2,}", t)) >= 2 else ""


def candidate(page: dict, f: dict) -> tuple[dict | None, str]:
    """Turn one API page into a download candidate, or (None, reason it was skipped)."""
    if "imageinfo" not in page:
        return None, "no_file"
    i = page["imageinfo"][0]
    if not i.get("mime", "").startswith("video/"):
        return None, "not_video"
    meta = i.get("extmetadata", {})
    lic = SPDX.get(meta.get("LicenseShortName", {}).get("value", ""))
    if lic not in ALLOWED_LICENSES:
        return None, "license_unknown"
    dur, mb = float(i.get("duration") or 0), i["size"] / 2**20
    if not f["min_s"] <= dur <= f["max_s"]:
        return None, "duration"
    if mb > f["max_mb"]:
        return None, "too_big"
    if min(i.get("width", 0), i.get("height", 0)) < f["min_side"]:
        return None, "low_resolution"
    author = html.unescape(re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", ""))).strip()
    return {"title": page["title"], "url": i["url"], "sha1": i["sha1"], "size_mb": round(mb, 2),
            "duration": dur, "width": i.get("width"), "height": i.get("height"), "license": lic,
            "license_url": meta.get("LicenseUrl", {}).get("value", ""), "author": author,
            "source": i["descriptionurl"]}, "ok"


def safe_name(title: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", title.removeprefix("File:"))


def download(c: dict, out: Path) -> Path:
    """Download, check SHA-1 against Commons, write the license and caption-hint sidecars."""
    dst = out / safe_name(c["title"])
    if not dst.exists():
        data = get(c["url"])
        if hashlib.sha1(data).hexdigest() != c["sha1"]:
            raise ValueError(f"checksum mismatch for {c['title']}")  # nothing written
        dst.write_bytes(data)
    dst.with_name(dst.stem + ".license.json").write_text(json.dumps(
        {k: c[k] for k in ("license", "author", "source", "license_url", "sha1")}, ensure_ascii=False), encoding="utf-8")
    hint = caption_hint(c["title"])
    if hint and not dst.with_suffix(".txt").exists():  # never overwrite a hand-written caption
        dst.with_suffix(".txt").write_text(hint, encoding="utf-8")
    return dst


def fetch(out: Path, categories: list[str] = (), titles: list[str] = (), depth: int = 1,
          max_videos: int = 100, max_total_mb: float = 2000, filters: dict | None = None,
          dry_run: bool = False, pause: float = 1.0, progress=None) -> dict:
    f = {**DEFAULT_FILTERS, **(filters or {})}
    progress = progress or (lambda *a: None)
    pages = list_titles(list(titles)) if titles else []
    for k, cat in enumerate(categories):
        progress(k, len(categories), f"Searching Wikimedia Commons: {cat}")
        pages += list_category(cat, depth)
    seen, chosen, skipped = set(), [], {}
    for p in pages:
        if p.get("title") in seen:
            continue
        seen.add(p.get("title"))
        c, why = candidate(p, f)
        if c is None:
            skipped[why] = skipped.get(why, 0) + 1
        elif len(chosen) < max_videos and sum(x["size_mb"] for x in chosen) + c["size_mb"] <= max_total_mb:
            chosen.append(c)
        else:
            skipped["over_budget"] = skipped.get("over_budget", 0) + 1
    report = {"found": len(seen), "chosen": len(chosen), "chosen_mb": round(sum(c["size_mb"] for c in chosen), 1),
              "skipped": skipped, "licenses": {}, "failed": []}
    for c in chosen:
        report["licenses"][c["license"]] = report["licenses"].get(c["license"], 0) + 1
    if dry_run:
        return report
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate(chosen):
        progress(i, len(chosen), f"Downloading {c['title'].removeprefix('File:')} ({c['size_mb']:.0f} MB)")
        try:
            fresh = not (out / safe_name(c["title"])).exists()
            download(c, out)
            if fresh:
                time.sleep(pause)  # be polite to Commons
        except Exception as e:  # one bad file must not stop the rest
            report["failed"].append({"title": c["title"], "error": str(e)[:200]})
    (out / "fetch_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
