# Video Data Engine (VDE): Development and Testing Plan

Goal: one command takes a folder of footage you own or licensed and produces a
**license-clean, scored, captioned, trainer-ready video LoRA dataset**, on a
6 GB GTX 1060.

Rule for every step: write the smallest code that works, write a test that proves it,
and run the test before moving to the next step. Tests use tiny synthetic videos made
by ffmpeg (`testsrc`, `color`), so they need no internet and no real footage.

## Scope

In scope now (from the market report): the must-haves M1–M5, plus S4 (fast review UI).

| Report item | What we build | Where |
|---|---|---|
| M2 Bring your own footage | `ingest`: scan a local folder, read license sidecars | `vde/ingest.py` |
| License gate (existing USP) | SPDX allow-list. Unknown or missing license means reject. ATTRIBUTION.md | `vde/ingest.py`, `vde/export.py` |
| Scene split | PySceneDetect AdaptiveDetector, then ffmpeg stream-copy cuts | `vde/split.py` |
| M3 Store every score | blur, motion, brightness (OpenCV) + aesthetic (CLIP + LAION head) in `manifest.jsonl` | `vde/score.py`, `vde/clipmodel.py` |
| M3 Filter later | `vde filter` re-filters the manifest with no re-processing | `vde/cli.py` |
| M4 Caption alignment | CLIP text-frame similarity. Low score is flagged `needs_review` | `vde/clipmodel.py` |
| Dedup | CLIP frame embeddings, cosine ≥ 0.95 marks a duplicate | `vde/clipmodel.py` |
| M1 Trainer-ready export | profiles `wan21`, `wan22`, `hunyuan`, `ltx`, `cogvideox`, `generic`: fps resample, 4N+1/8N+1 frames, resize + crop, `.mp4` + `.txt`, musubi `dataset.toml`, finetrainers `videos.txt`/`prompts.txt` | `vde/export.py` |
| M2 Yield estimator | keep rate from the manifest, raw videos needed for N clips | `vde/cli.py` |
| M5 GTX 1060 benchmark | time, clips/hour, peak VRAM, peak RAM per stage, written to `BENCHMARK.md` | `vde/bench.py` |
| S4 Review UI | Angular page: previews, scores, keys A/R/J/K, bulk accept by score | `review-ui/` served by `vde review` |

Postponed (from report section 5, "cut or postpone"): online sources and downloader,
VLM captioning, TransNetV2, Telegram bot, LangGraph, active-learning reranker, EU summary,
dataset versioning. Captions for now come from a `<video>.txt` sidecar or a
`--caption` default. That is enough to test M4 and M1.

## Design decisions (kept simple on purpose)

- **One model.** CLIP ViT-L/14 (OpenAI weights via `open_clip`) does aesthetic, alignment and
  dedup. The LAION aesthetic head is trained on CLIP-L/14 features, so one model covers all three
  and fits 6 GB. SigLIP would mean a second model.
- **No database or queue.** State is `manifest.jsonl`, one JSON line per clip. Re-runs read it.
- **No FAISS.** Dedup is a numpy matrix product. That is fast for up to tens of thousands of clips.
- **ffmpeg does all video writing.** Python only decides parameters.
- **Plain argparse CLI**, one module per stage, plain functions.

## License sidecar format

Per video: `clip.mp4` + `clip.license.json`, or one `licenses.json` for the whole folder:

```json
{"license": "CC-BY-4.0", "author": "Jane Doe", "source": "https://..."}
```

Allowed SPDX IDs: `CC0-1.0`, `CC-BY-4.0`, `CC-BY-SA-4.0`, `PDM` (public domain mark),
`OWNED` (your own footage). Anything else, or no file, is rejected with reason `license_unknown`.

## Steps, checks and tests

| # | Step | Done when (test) |
|---|---|---|
| 1 | Venv + packages | `torch.cuda.is_available()` is True on the GTX 1060 |
| 2 | Ingest + license gate | `test_ingest.py`: allowed license kept, unknown/missing rejected with a reason, folder-level `licenses.json` works |
| 3 | Scene split | `test_split.py`: a video made of 2 different scenes splits into 2 clips; too-short pieces dropped |
| 4 | Scores + manifest + filter | `test_score.py`: blurred video has lower sharpness than sharp one; static video has motion ≈ 0; `filter` keeps/drops by threshold without re-running |
| 5 | CLIP aesthetic, alignment, dedup | `test_clip.py` (marked `gpu`): a red video matches "a red screen" better than "a dog"; two copies of a clip are deduped; aesthetic returns a float in 0–10 |
| 6 | Export profiles | `test_export.py`: wan21 output is 16 fps with 4N+1 frames at bucket resolution (checked with ffprobe); `.txt` next to every `.mp4`; `dataset.toml`, `videos.txt`, `prompts.txt`, `ATTRIBUTION.md` written |
| 7 | Yield estimator + benchmark | `test_estimate.py`: math is right on a fixed manifest; `vde bench` writes `BENCHMARK.md` with VRAM and clips/hour |
| 8 | Angular review UI | `ng build` passes; `ng test` passes; Python `test_review_api.py`: GET clips, POST accept/reject updates the manifest |
| 9 | End to end | `test_e2e.py`: `vde run` on a sample folder, then `vde export --profile wan21` gives a valid dataset |

Run all tests: `.venv\Scripts\python -m pytest -q` (add `-m "not gpu"` to skip the model tests).

## Phase 2 (should-haves S2, S3, S5)

Status of Phase 1: all 9 steps done. Real test: 8 Wikimedia Commons videos → 18 clips → 3 kept.

| # | Step | Done when (test) |
|---|---|---|
| 10 | Checksums (S2) | `test_versioning.py`: manifest rows carry `source_sha256`; `dataset.jsonl` has a `sha256` per exported clip that matches the file |
| 11 | Version + diff (S5) | Same captions and clips give the same `version`; editing one caption changes it; `vde diff` reports added / removed / changed; a re-export removes files of clips no longer selected |
| 12 | EU training summary (S3) | `test_summary.py`: `TRAINING_CONTENT_SUMMARY.md` lists modality, clip count and duration, sources by domain with %, license breakdown, filter funnel, license rejects, "not legal advice" |

| 13 | Per-clip VLM captions (M4) | `test_caption.py`: only exportable clips captioned, human edits never touched, hint kept once on re-runs; GPU: a red clip is described as red. Real run: 18 Commons clips, 8 → 16 distinct captions, mean CLIP match 0.276 → 0.289 |

| 14 | Sideways + burned-in text | `test_checks.py`: clean CC0 frame has no text, drawn-on text is found, moving text is not an overlay, ffmpeg timecode is found; GPU: frame turned 90 degrees scores above the threshold, upright below; `vde rescore` keeps reviews. Real run: flags the sideways mountain video and all 4 Trinity clips (+1 false positive) |

| 15 | More legal footage (Gap 1) | `test_commons.py` (offline, faked API): license / duration / size / resolution filters, SHA-1 mismatch is not saved, re-run resumes, budget limits, hand-written captions kept, the license gate accepts fetched files. Gate widened to CC BY / BY-SA 2.0-3.0 (decided 2026-12-16). Dry run: ~850 usable videos in 6 categories |

| 16 | Real batch test | 55 videos → 390 clips → 79 kept → 72 exported, 575 clips/hour, 0.9 / 4.5 GB VRAM (BENCHMARK.md). Audit by eye fixed: text-line shape rule (11 false-positive videos → 0), sideways threshold 0.03 → 0.35, caption check on the VLM sentence only and min_align 0.23 → 0.20 (27 → 7 flags), filters.json keeps only user choices, title IDs removed from hints |

Known from the real batch: edited videos (NASA) give montage clips because scene detection misses some
cuts: this is S1. Title hints can contain author or place names in other languages; edit them in the
review UI or delete the `.txt` before `vde run`.

| 17 | Shot detection (S1) | `test_shots.py`: scoring maths, a real 1 s dissolve stays out of both clips, PySceneDetect fallback. `vde shot-eval` on 20 test videos (80 known transitions from real shots): montage clips 34% → 0%, blended edges 22% → 0%, 86% footage kept, faster. No hand labelling needed: test videos are built with ffmpeg xfade at known times |

Later: optional check of `vde shot-eval` against a few hand-labelled real videos (generated test videos cover S1),
downstream LoRA A/B test.

## Metrics to report later (README / résumé)

Keep rate per stage (funnel), clips/hour and peak VRAM per stage on the GTX 1060,
% rejected by license, caption-alignment score spread, review minutes per 100 clips.
A downstream LoRA A/B test (curated vs random) is the strongest proof, and comes after this plan.
