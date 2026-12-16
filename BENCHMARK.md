# Benchmark

GPU: **NVIDIA GeForce GTX 1060 6GB** (Pascal, fp16, no bf16), 8 GB system RAM, Windows 11.

## Real footage: 55 Wikimedia Commons videos (2026-12-16)

Input: `vde fetch`, 10 videos from each of 6 categories (waterfalls, aerial, dogs, cats, sea, rivers),
1.7 GB, 8 licenses, every file checked against Commons' SHA-1.

| Stage | Seconds | Share | Clips/hour (stage alone) |
|---|---|---|---|
| split (scene detection + cut) | 1005 | 41% | 1397 |
| score (sharpness, motion, brightness, burned-in text) | 867 | 36% | 1619 |
| CLIP (aesthetic, alignment, sideways, embeddings) | 551 | 23% | 2549 |
| load CLIP | 14 | - | - |
| **`vde run` total** | **2442** | | **575 clips/hour** |
| `vde caption` (SmolVLM2-2.2B, 79 kept clips, incl. model loads and CLIP re-check) | 526 | | ~540 clips/hour (6.7 s/clip) |

Peak VRAM: **0.9 GB** for `vde run` (CLIP ViT-L/14 fp16), **4.5 GB** for `vde caption` (VLM alone; CLIP is
loaded only after the VLM is freed). Peak RAM: 3.5 GB.

Funnel: 55 videos → 390 clips → 79 kept (20%) → 7 flagged for caption review → **72 exported** (wan21).
Drops: duplicate 210, low aesthetic 165, burned-in text 57 (6 videos, all real overlays),
static 23, sideways 11 (2 videos, both really rolled/sideways), bad exposure 3, blurry 2.
Yield: 1.44 kept clips per source video, so about 349 videos for a 500-clip dataset.

Slowest stages are scene detection and scoring, both on the CPU.

## Synthetic footage (first run)

6 synthetic 720p videos (`scripts/make_sample_footage.py`): 16 clips in 64 s, 895 clips/hour, 0.9 GB VRAM.
Speed only; test patterns do not give a meaningful keep rate.
