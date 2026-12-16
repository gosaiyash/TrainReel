"""Command line: python -m vde <command> ...

  run       footage folder -> scored manifest.jsonl
  filter    re-apply thresholds to a manifest (no re-processing)
  estimate  how many raw videos you need for N final clips
  export    manifest -> trainer-ready dataset (wan21, wan22, hunyuan, ltx, cogvideox, generic)
  bench     run + timing / VRAM report (BENCHMARK.md)
  review    open the review UI for a manifest
  caption   per-clip captions from a local VLM, checked with CLIP
  fetch     download openly licensed videos from Wikimedia Commons (by category)
  rescore   add sideways / burned-in-text scores to an existing manifest
  shot-eval measure shot detection on test videos with known cuts, dissolves and fades
  diff      compare two exported datasets (added / removed / changed clips)
  summary   EU AI Act-style training content summary for an export
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from .export import PROFILES, export
from .pipeline import DEFAULTS, apply_filters, estimate_raw_needed, save_filters
from .util import read_manifest, write_manifest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="vde", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run"); r.add_argument("input"); r.add_argument("out")
    r.add_argument("--caption", default="", help="caption when a video has no .txt sidecar")
    r.add_argument("--no-clip", action="store_true", help="skip the CLIP model (CPU scores only)")

    f = sub.add_parser("filter"); f.add_argument("manifest")
    for k, v in DEFAULTS.items():
        f.add_argument(f"--{k.replace('_', '-')}", type=float, default=v)

    e = sub.add_parser("estimate"); e.add_argument("manifest"); e.add_argument("--target", type=int, default=100)

    x = sub.add_parser("export"); x.add_argument("manifest"); x.add_argument("out")
    x.add_argument("--profile", choices=PROFILES, default="wan21")

    b = sub.add_parser("bench"); b.add_argument("input"); b.add_argument("out"); b.add_argument("--no-clip", action="store_true")

    v = sub.add_parser("review"); v.add_argument("manifest"); v.add_argument("--port", type=int, default=8765)

    c = sub.add_parser("caption"); c.add_argument("manifest")
    c.add_argument("--all", action="store_true", help="caption dropped clips too (default: only exportable ones)")
    c.add_argument("--model", default=None, help="Hugging Face VLM id (default SmolVLM2-2.2B-Instruct)")

    rs = sub.add_parser("rescore"); rs.add_argument("manifest")
    rs.add_argument("--no-clip", action="store_true", help="text check only (sideways needs CLIP)")

    fe = sub.add_parser("fetch", help="download openly licensed videos from Wikimedia Commons")
    fe.add_argument("out"); fe.add_argument("--category", action="append", default=[])
    fe.add_argument("--titles", help="text file with one Commons file name per line")
    fe.add_argument("--depth", type=int, default=1, help="subcategory levels to include")
    fe.add_argument("--max-videos", type=int, default=100); fe.add_argument("--max-total-mb", type=float, default=2000)
    fe.add_argument("--dry-run", action="store_true", help="only show what would be downloaded")

    se = sub.add_parser("shot-eval", help="measure shot detection on test videos built from kept clips")
    se.add_argument("manifest"); se.add_argument("out"); se.add_argument("--videos", type=int, default=20)

    d = sub.add_parser("diff"); d.add_argument("old"); d.add_argument("new")

    s = sub.add_parser("summary"); s.add_argument("manifest"); s.add_argument("dataset")

    a = ap.parse_args(argv)
    if a.cmd == "run":
        from .pipeline import run
        rows = run(Path(a.input), Path(a.out), a.caption, use_clip=not a.no_clip)
        _summary(rows)
    elif a.cmd == "filter":
        path = Path(a.manifest)
        thresholds = {k: getattr(a, k) for k in DEFAULTS}
        rows = apply_filters(read_manifest(path), thresholds)
        write_manifest(path, rows)
        save_filters(path.with_name("filters.json"), thresholds)
        _summary(rows)
    elif a.cmd == "estimate":
        rows = read_manifest(Path(a.manifest))
        print(json.dumps(estimate_raw_needed(rows, len({r["source_video"] for r in rows}), a.target), indent=2))
    elif a.cmd == "export":
        done = export(read_manifest(Path(a.manifest)), Path(a.out), a.profile)
        print(f"exported {len(done)} clips to {a.out} ({a.profile})")
    elif a.cmd == "bench":
        from .bench import bench
        print(json.dumps(bench(Path(a.input), Path(a.out), use_clip=not a.no_clip), indent=2))
    elif a.cmd == "review":
        from .review import serve
        serve(Path(a.manifest), a.port)
    elif a.cmd == "caption":
        _caption(Path(a.manifest), a.model, a.all)
    elif a.cmd == "rescore":
        _rescore(Path(a.manifest), use_clip=not a.no_clip)
    elif a.cmd == "fetch":
        from .commons import fetch
        titles = [l.strip() for l in open(a.titles, encoding="utf-8") if l.strip()] if a.titles else []
        print(json.dumps(fetch(Path(a.out), a.category, titles, a.depth, a.max_videos, a.max_total_mb,
                               dry_run=a.dry_run), indent=2))
    elif a.cmd == "shot-eval":
        from .shoteval import evaluate_splitter, make_testset
        pool = [Path(r["clip"]) for r in read_manifest(Path(a.manifest)) if r["status"] == "keep" and r["duration"] >= 5]
        print(json.dumps(evaluate_splitter(make_testset(pool, Path(a.out), a.videos)), indent=2))
    elif a.cmd == "diff":
        from .versioning import diff
        print(json.dumps(diff(Path(a.old), Path(a.new)), indent=2))
    elif a.cmd == "summary":
        from .summary import write_summary
        print(f"wrote {write_summary(Path(a.manifest), Path(a.dataset))}")


def _caption(path: Path, model: str | None, all_clips: bool) -> None:
    """VLM captions -> free the VLM -> CLIP re-checks each new caption -> re-apply saved filters."""
    from .caption import DEFAULT_MODEL, Captioner, caption_rows, realign
    from .clipmodel import Clip
    rows = read_manifest(path)
    cap = Captioner(model or DEFAULT_MODEL)
    done = caption_rows(rows, cap, only_exportable=not all_clips)
    cap.close()
    if done:
        realign(done, Clip())
    filters = path.with_name("filters.json")
    apply_filters(rows, json.loads(filters.read_text(encoding="utf-8")) if filters.exists() else None)
    write_manifest(path, rows)
    for r in done:
        print(f"[align {r['align']:.3f}{' FLAG' if r['needs_review'] else ''}] {r['id']}: {r['caption']}")
    _summary(rows)


def _rescore(path: Path, use_clip: bool) -> None:
    """Add the sideways and burned-in-text scores to an existing manifest. Reviews and captions are kept."""
    from .checks import TextDetector, sideways_score
    from .score import sample_frames
    rows = read_manifest(path)
    detector = TextDetector()
    clip_model = None
    if use_clip:
        from .clipmodel import Clip
        clip_model = Clip()
    for r in rows:
        frames = sample_frames(r["clip"], 4)
        r["text_overlay"] = detector.text_overlay(frames)
        r["sideways"] = sideways_score(clip_model, frames) if clip_model else None
    filters = path.with_name("filters.json")
    saved = json.loads(filters.read_text(encoding="utf-8")) if filters.exists() else {}
    apply_filters(rows, saved)  # saved = the user's own choices; defaults fill the rest
    write_manifest(path, rows)
    _summary(rows)


def _summary(rows: list[dict]) -> None:
    kept = sum(r["status"] == "keep" for r in rows)
    reasons = Counter(x for r in rows for x in r["reasons"])
    # only clips that could be exported need a caption review; dropped ones are never exported
    flagged = sum(r["needs_review"] and (r["status"] == "keep" or r.get("review") == "accepted") for r in rows)
    print(f"{len(rows)} clips, {kept} kept, {flagged} need caption review, drop reasons: {dict(reasons)}")
