# Benchmark

GPU: **NVIDIA GeForce GTX 1060 6GB** (Pascal, fp16, no bf16), 8 GB system RAM, Windows 11.

## Real footage: 55 Wikimedia Commons videos (2026-12-16)

Input: `vde fetch`, 10 videos from each of 6 categories (waterfalls, aerial, dogs, cats, sea, rivers),
1.7 GB, 8 licenses, every file checked against Commons' SHA-1.

| Stage | Seconds | Share | Clips/hour (stage alone) |
|---|---|---|---|
| split (TransNetV2 shot detection + cut) | 776 | 35% | 1874 |
| score (sharpness, motion, brightness, burned-in text) | 868 | 39% | 1675 |
| CLIP (aesthetic, alignment, sideways, embeddings) | 568 | 26% | 2560 |
| **`vde run` total** | **2232** | | **652 clips/hour** |
| `vde caption` (SmolVLM2-2.2B, measured on the previous run: 79 clips, incl. model loads and CLIP re-check) | 526 | | ~540 clips/hour (6.7 s/clip) |

Peak VRAM: **1.05 GB** for `vde run` (CLIP ViT-L/14 fp16 + TransNetV2), **4.5 GB** for `vde caption` (VLM
alone; CLIP is loaded only after the VLM is freed). Peak RAM: 3.5 GB.

Funnel: 55 videos → 404 clips → **86 kept (21%)**. Drops: duplicate 206, low aesthetic 165, burned-in text 69
(all from the 6 videos with real overlays), static 31, sideways 11 (2 videos, both really rolled/sideways),
bad exposure 7, blurry 3. Yield: 1.56 kept clips per source video, so about 320 videos for a 500-clip dataset.

Splitter change (2026-12-16): PySceneDetect AdaptiveDetector → TransNetV2. Same 55 videos: split stage
1005 s → 776 s, 390 → 404 clips, 79 → 86 kept, 575 → 652 clips/hour; and on test videos with known
transitions, clips spanning two shots 34% → 0% (see README, `vde shot-eval`).

Slowest stage is now scoring (CPU: motion and the text detector), then the split.

## Synthetic footage (first run)

6 synthetic 720p videos (`scripts/make_sample_footage.py`): 16 clips in 64 s, 895 clips/hour, 0.9 GB VRAM.
Speed only; test patterns do not give a meaningful keep rate.
