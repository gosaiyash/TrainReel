# TrainReel

Turn footage you own or licensed into a **license-clean, scored, captioned, trainer-ready dataset**
for fine-tuning video AI models (Wan, HunyuanVideo, LTX-Video, CogVideoX), on a 6 GB consumer GPU
(tested on a GTX 1060). Python package: `vde` (video data engine).

![Reviewing clips in TrainReel](docs/media/demo-review.gif)

**[Watch the full 2-minute demo (MP4)](docs/media/demo.mp4)**: a real run from three Commons videos to an
exported dataset, recorded from the app. Waiting for processing and AI captions is sped up, nothing is cut.

| 1. Footage | 2. Process |
|---|---|
| ![Footage: your folder and Wikimedia Commons](docs/media/01-footage.png) | ![Process: clip length, quality checks, results](docs/media/02-process.png) |
| **3. Review** | **4. Export** |
| ![Review: contact sheet and clip inspector](docs/media/03-review.png) | ![Export: model, size, frame rate and length](docs/media/04-export.png) |

See [PLAN.md](PLAN.md) for the development and testing plan, and [BENCHMARK.md](BENCHMARK.md) for
measured speed and memory.

## Setup

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd review-ui; npm install; npx ng build; cd ..
```

ffmpeg and ffprobe must be on PATH. The first run downloads CLIP ViT-L/14 (~1.7 GB) and the
LAION aesthetic head (~3 KB) once.

## The app (for everyone)

```powershell
.venv\Scripts\python -m vde app --workspace my_project
```

Opens TrainReel at http://127.0.0.1:8765, a project in the folder `my_project` (created if missing). Four steps:

1. **Footage**: pick your footage folder (folder browser), give your own videos a license ("My own footage",
   CC0, CC BY, ...) after confirming you have the rights, and/or download free videos from Wikimedia Commons by
   topic (check what is available first, then download).
2. **Process**: clip length (shortest/longest), a fallback caption, AI checks on/off, then *Process footage*;
   *Write captions* with AI; quality rules as plain sliders with a live preview; how many more videos you need
   for your goal; advanced tools (update checks, speed test, scene-cut accuracy test).
3. **Review**: the clip grid (see below). Every score has a plain name and grade: Visual quality (Great/Good/Low),
   Caption accuracy, Sharpness (Sharp/Soft/Blurry), Movement (Calm/Lively/Barely moves/Too shaky), Lighting,
   Text on screen, Orientation. Hover a name for what it measures.
4. **Export**: pick the model you will train (Wan 2.1/2.2, HunyuanVideo, LTX-Video, CogVideoX, or keep the source);
   each shows its resolution, frame rate and clip length, and you can set your own (rounded to what trainers
   accept). Shows what changed since the last export, opens the folder, and shows the training summary.

Long tasks run in the background with a progress bar; re-processing keeps your approvals and edited captions.
The command-line tools below do the same things and stay available.

## Input: footage + licenses

Put videos in a folder. Each video needs a license, either `name.license.json` next to it
or one `licenses.json` for the folder (`"*"` means every file):

```json
{"license": "CC-BY-4.0", "author": "Jane Doe", "source": "https://..."}
```

Allowed: `CC0-1.0`, `PDM` (public domain), `OWNED`, and CC BY / CC BY-SA versions 2.0, 2.5, 3.0 and 4.0
(e.g. `CC-BY-SA-3.0`). All allow commercial use with credit; `ATTRIBUTION.md` notes share-alike terms.
Non-commercial (NC), no-derivatives (ND), GFDL-only, anything else, or no license
means the file is rejected (listed in `rejected.jsonl`). Optional caption: `name.txt`.

## Use

```powershell
.venv\Scripts\python -m vde run footage out --caption "default caption"   # split, score, CLIP, dedup
.venv\Scripts\python -m vde filter out\manifest.jsonl --min-aesthetic 5.5   # re-filter, no re-run (saved in filters.json; only values you change are saved, so new defaults still apply)
.venv\Scripts\python -m vde estimate out\manifest.jsonl --target 200        # raw videos needed
.venv\Scripts\python -m vde caption out\manifest.jsonl                      # per-clip captions (local VLM) + CLIP check
.venv\Scripts\python -m vde rescore out\manifest.jsonl                      # add new checks to an old manifest, keeps reviews
.venv\Scripts\python -m vde review out\manifest.jsonl                       # review UI on :8765
.venv\Scripts\python -m vde export out\manifest.jsonl dataset --profile wan21
.venv\Scripts\python -m vde bench footage out                               # writes out\BENCHMARK.md
.venv\Scripts\python -m vde summary out\manifest.jsonl dataset               # EU-style training content summary
.venv\Scripts\python -m vde diff dataset_old dataset                          # clips added / removed / changed
```

Export profiles: `wan21`, `wan22` (16 fps, 4N+1, max 81), `hunyuan` (24 fps, 4N+1, max 129),
`ltx` (24 fps, 8N+1, max 121), `cogvideox` (8 fps, exactly 49 frames, 720x480), `generic`.
Output: `videos/*.mp4` + `.txt`, musubi-tuner `dataset.toml`, finetrainers `videos.txt` /
`prompts.txt`, `ATTRIBUTION.md`, and `dataset.jsonl` + `VERSION` (SHA-256 of every clip and
its source video; the version changes when any clip or caption changes). Re-exporting into the same
folder removes clips that are no longer selected, because trainers read the whole folder.
`vde summary` writes `TRAINING_CONTENT_SUMMARY.md`, laid out after the EU AI Act training-content
template (a helper draft, not legal advice).

Review UI: a grid of clip cards (thumbnail, looping preview, status badge, caption, aesthetic and
caption-match bars, drop reasons, quick accept/reject) with tabs for flagged / kept / dropped / all,
search, sort (best aesthetic, weakest caption match, longest) and bulk accept. It shows 24 cards and
loads 24 more as you scroll; a card's video plays only while the card is on screen. The detail panel
(a slide-in panel on narrow screens) has a sharper preview, the caption editor (**Ctrl+Enter** saves),
all scores and the license. Keys: **A** accept, **R** reject, **U** undo, **J/→** next, **K/←**
previous, **/** search, **Esc** close the panel. The server makes every thumbnail and preview in the
background when it starts (kept clips first) and lets the browser cache them, so scrolling never waits
on ffmpeg (a preview made on demand took 0.3-0.8 s; a ready one 0.007 s).
Clips with a weak caption match are flagged and only exported after you accept them.
Accepting a dropped clip overrides the filters: a human accept always goes into the export.

## Try it on real open footage

```powershell
.venv\Scripts\python -m vde fetch footage --category "Videos of waterfalls" --max-videos 20 --dry-run
.venv\Scripts\python -m vde fetch footage --category "Videos of waterfalls" --category "Aerial videos" --max-videos 20
.venv\Scripts\python -m vde run footage out
```

`vde fetch` searches a Commons category and its subcategories (`--depth`, default 1) and filters on
Commons' own metadata **before** downloading: allowed license, 3–300 s, at most 200 MB, short side at
least 480 px. Every download is checked against Commons' SHA-1; a mismatch is not saved. Each video gets
`name.license.json` (SPDX ID, author, license URL, source page, SHA-1) and a `name.txt` caption hint from
its title (camera names like `VID 20190101` give none; a hand-written `.txt` is never replaced). Re-running
skips files you already have. `--dry-run` shows counts and skip reasons; `fetch_report.json` lists failures.
`--titles list.txt` fetches exact file names instead (`scripts\fetch_commons.py list.txt out` still works).

Supply (dry run, Dec 2026): Videos of waterfalls 373 usable, cats 140, rivers 117, dogs 94, aerial 73,
sea 49: about 850 videos / 31 GB from six categories.

## Per-clip captions (`vde caption`)

SmolVLM2-2.2B-Instruct (Apache-2.0, ~8.4 GB download once) looks at 6 frames of each kept clip and
writes 1-2 sentences. The per-video caption file stays in front of it (the model cannot see "a
timelapse" or place names), so `animals in a park in Malaga` becomes `Animals in a park in Malaga,
Spain. A white and grey seagull walks on a paved path in a park.` Then the VLM is unloaded, CLIP
re-scores the VLM's own sentence (not the title prefix, which is not a visual claim) and weak matches
are flagged for review. Human-edited captions are never
touched. `--all` captions dropped clips too. On a GTX 1060: ~2.7 s per clip, 4.5 GB VRAM peak.
Smaller GPU: `--model HuggingFaceTB/SmolVLM2-500M-Video-Instruct` (1.1 GB, ~1.3 s, more mistakes).
Small VLMs still make object mistakes (it called pigeons "a cat"); the CLIP check catches captions
about the wrong scene, not one wrong animal, so look through captions in the review UI.

## Sideways video and burned-in text

Every clip gets two more scores, and a clip over the threshold is dropped (change with `vde filter`):

| Score | How | Drops when | Reason |
|---|---|---|---|
| `sideways` | CLIP: does a 90-degree turned copy look more upright than the original? | > 0.35 | `sideways` |
| `text_overlay` | OpenCV DB text detector (PP-OCRv3, Apache-2.0, 2.4 MB download once): share of the frame covered by text that stays in the same place | > 0.003 | `burned_in_text` |

Calibrated on 63 Commons videos (408 clips), every flagged video checked by eye. Sideways: real
sideways or steeply rolled videos score 0.45-0.71, upright ones up to 0.29; mildly sideways shots can
slip through. Text: only long, thin boxes (text lines) that stay in place count, which removed every
false positive on fur, rocks and carpet while keeping all real subtitles, credits and infographics;
small corner text is caught 12 of 14 times; lit windows in a static night shot are a known false
positive. Text that moves with the camera, like street signs, is not counted. ffmpeg's `testsrc2` pattern has a burned-in timecode and is correctly dropped.

## Shot detection (`vde shot-eval`)

Clips are cut with TransNetV2 (MIT, `transnetv2-pytorch`, weights in the package, 0.2 GB VRAM): its
"many-hot" output marks every frame of a cut, dissolve or fade, and 0.25 s more is trimmed next to each
transition so no clip starts or ends mid-dissolve. Without the package it falls back to PySceneDetect.

`vde shot-eval out\manifest.jsonl shot_eval` measures this without hand labelling: it joins kept clips
into 20 test videos with hard cuts, dissolves and fades at known times, runs the splitter, and reports
precision/recall per transition type, the share of clips that span two shots (montage) or contain a
blend, and how much footage is kept. On 80 transitions from real Commons shots:

| Splitter | Montage clips | Clips with blended edge | Footage kept | Time |
|---|---|---|---|---|
| PySceneDetect AdaptiveDetector (old) | 34% | 22% | 100% | 41 s |
| TransNetV2 many-hot 0.3 + 0.25 s guard (now) | 0% | 0% | 86% | 31 s |

On a real edited NASA video it finds 41 shots instead of 20; 10 of the first 12 clips are single shots
(one slow wipe and one animated graphic remain).

## Tests

```powershell
.venv\Scripts\python -m pytest -q                 # everything (GPU tests load CLIP)
.venv\Scripts\python -m pytest -q -m "not gpu"    # fast, CPU only
cd review-ui; npx ng test --watch=false           # Angular UI
```

## What each clip stores (`manifest.jsonl`)

`sharpness` (Laplacian variance), `motion` (0–1), `brightness` (0–1), `aesthetic` (LAION, ~1–10),
`align` (CLIP caption-frame cosine), `dup_of`, `status` + `reasons`, `needs_review`, `review`,
plus license, author, source, size, fps, frames, duration.

## Not built yet

Downstream LoRA A/B test, per-trainer caption styles. See PLAN.md.
