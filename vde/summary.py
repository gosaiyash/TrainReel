"""Training content summary (report item S3).

Laid out after the European Commission's "Template for the Public Summary of Training Content"
(AI Act Art. 53(1)(d), published 24 July 2025): general information, data sources, data processing.
It is a helper draft for the model provider, not legal advice.
"""
import json
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from .ingest import ALLOWED_LICENSES
from .pipeline import DEFAULTS
from .util import read_manifest
from .versioning import load_dataset

TODO = "*[to be completed by the model provider]*"


def _pct(n: int, total: int) -> str:
    return f"{100 * n / total:.1f}%" if total else "0%"


def _table(head: str, counts: Counter, total: int) -> list[str]:
    lines = [f"| {head} | Clips | Share |", "|---|---|---|"]
    return lines + [f"| {k} | {n} | {_pct(n, total)} |" for k, n in counts.most_common()]


def write_summary(manifest: Path, dataset: Path) -> Path:
    manifest, dataset = Path(manifest), Path(dataset)
    rows = read_manifest(manifest)
    rejected = read_manifest(manifest.with_name("rejected.jsonl"))
    filters_file = manifest.with_name("filters.json")
    own = json.loads(filters_file.read_text(encoding="utf-8")) if filters_file.exists() else {}
    filters = {**DEFAULTS, **own}
    ds = load_dataset(dataset)
    clips = ds["clips"]
    n = len(clips)

    seconds = sum(c["duration"] for c in clips)
    sizes = sorted({f"{c['width']}x{c['height']}" for c in clips})
    fps = sorted({c["fps"] for c in clips})
    words = sum(len(c["caption"].split()) for c in clips)
    domains = Counter(urlparse(c["source"]).netloc or "Own / local footage" for c in clips)
    licenses = Counter(c["license"] for c in clips)
    reasons = Counter(r for row in rows for r in row.get("reasons", []))
    accepted = [r for r in rows if r.get("review") == "accepted"]
    overrides = sum(r["status"] == "drop" for r in accepted)
    n_rejected = sum(r.get("review") == "rejected" for r in rows)
    edited = sum(bool(r.get("caption_edited")) for r in rows)
    vlm = sum(c.get("caption_source") == "vlm" for c in clips)
    profile = clips[0]["profile"] if clips else "-"

    md = [
        "# Training Content Summary (helper draft)", "",
        "> Laid out after the European Commission's *Template for the Public Summary of Training Content* "
        "(AI Act Art. 53(1)(d), 24 July 2025). Generated from the dataset files. "
        "**This is a helper, not legal advice.** The model provider must check and complete it.", "",
        "## 1. General information", "",
        f"- Provider: {TODO}", f"- Model: {TODO}",
        f"- Dataset version: `{ds['version']}` (export profile `{profile}`), summary written {date.today().isoformat()}",
        f"- Distinct source videos: {len({c['source_sha256'] for c in clips})} (identified by SHA-256)", "",
        "| Modality | Size | Details |", "|---|---|---|",
        f"| Video | {n} clips | {seconds / 3600:.3f} h ({seconds:.1f} s), {sum(c['frames'] for c in clips)} frames, "
        f"{', '.join(sizes) or '-'} px, {', '.join(f'{f:g}' for f in fps) or '-'} fps |",
        f"| Text | {n} captions | {words} words, one caption per clip |", "",
        "## 2. Data sources", "",
        "No web crawling was used. Every file was supplied as a local folder with an explicit license record "
        "(see `ATTRIBUTION.md` and `dataset.jsonl`).", "",
        *_table("Source domain", domains, n), "",
        *_table("License (SPDX)", licenses, n), "",
        "## 3. Data processing", "",
        f"- **License gate:** only {', '.join(sorted(ALLOWED_LICENSES))} are accepted; a missing or other "
        f"license means the file is never processed. {len(rejected)} file{'s' if len(rejected) != 1 else ''} "
        "rejected by the license gate.",
        f"- **Funnel:** {len({r['source_video'] for r in rows})} source videos → {len(rows)} scene clips → "
        f"{sum(r['status'] == 'keep' for r in rows)} kept by filters → {n} exported.",
        f"- **Filter drops:** {', '.join(f'{k}: {v}' for k, v in reasons.most_common()) or 'none'}.",
        f"- **Filter thresholds:** {', '.join(f'{k} = {v:g}' for k, v in filters.items()) or 'defaults'}.",
        "- **Quality checks:** sideways video (CLIP compares the frames with 90-degree turned copies) and "
        "burned-in text such as subtitles, titles and watermarks (OpenCV DB text detector, PP-OCRv3; only text "
        "that stays in place across frames counts).",
        "- **Deduplication:** CLIP ViT-L/14 frame embeddings, cosine similarity ≥ dup_threshold marks a duplicate.",
        f"- **Captions:** {vlm} written per clip by a local vision-language model (SmolVLM2; the per-video "
        f"caption file is kept in front), {n - vlm} taken from a caption file per source video; every caption "
        f"checked against the frames with CLIP; {edited} edited by a human.",
        f"- **Human review:** {n_rejected} rejected, {len(accepted)} accepted ({overrides} overriding a filter drop).",
        "- **Integrity:** SHA-256 of every exported clip and its source video is stored in `dataset.jsonl`.",
        f"- **Removal of illegal or harmful content:** {TODO}", "",
    ]
    out = dataset / "TRAINING_CONTENT_SUMMARY.md"
    out.write_text("\n".join(md), encoding="utf-8")
    return out
