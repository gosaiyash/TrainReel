"""Per-clip captions from a small local VLM (SmolVLM2, Apache-2.0), then a CLIP check (report item M4).

The model only sees the frames. The old per-video caption (sidecar .txt) is kept as `caption_hint`
and put in front of the model's text, so facts it cannot see ("a timelapse", place names) stay.
(Put in the prompt instead, small models just copy the hint.) A human-edited caption is never overwritten.

Tested on a GTX 1060 6 GB: 2.2B in fp16 with image tiling off peaks at 4.5 GB, ~2.7 s per clip.
Tiling on (the default) needs ~10x the tokens and does not fit next to the Windows desktop.
"""
import re
from pathlib import Path

import numpy as np

DEFAULT_MODEL = "HuggingFaceTB/SmolVLM2-2.2B-Instruct"
PROMPT = ("These are frames from one video clip, in order. Write one caption for a video "
          "generation dataset: 1-2 sentences describing the main subject, what moves or happens, and the "
          "camera (static, pan, zoom). Only describe what is visible.")


def clean(text: str) -> str:
    """Strip a 'Caption:' prefix and quotes, join lines, keep at most 3 sentences."""
    t = re.sub(r"^\s*caption\s*:\s*", "", " ".join(text.split()), flags=re.I).strip().strip('"\'').strip()
    sentences = re.split(r"(?<=[.!?])\s+", t)
    return " ".join(sentences[:3])


def merge(hint: str, text: str) -> str:
    """'animals in a park' + 'A seagull walks.' -> 'Animals in a park. A seagull walks.'"""
    hint = hint.strip().rstrip(".")
    return f"{hint[:1].upper()}{hint[1:]}. {text}" if hint else text


class Captioner:
    def __init__(self, model: str = DEFAULT_MODEL, device: str = "cuda"):
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor
        self.torch, self.device = torch, device
        # GTX 10xx (Pascal) has no bf16: use fp16 on GPU, fp32 on CPU.
        self.dtype = torch.float16 if device == "cuda" else torch.float32
        self.proc = AutoProcessor.from_pretrained(model)
        self.model = AutoModelForImageTextToText.from_pretrained(model, dtype=self.dtype).to(device).eval()

    def caption(self, frames: list[np.ndarray]) -> str:
        from PIL import Image
        images = [Image.fromarray(f) for f in frames]
        msgs = [{"role": "user", "content": [*({"type": "image"} for _ in images), {"type": "text", "text": PROMPT}]}]
        prompt = self.proc.apply_chat_template(msgs, add_generation_prompt=True)
        inputs = self.proc(text=prompt, images=[images], do_image_splitting=False, return_tensors="pt").to(self.device)
        inputs = {k: (v.to(self.dtype) if v.is_floating_point() else v) for k, v in inputs.items()}
        with self.torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=80, do_sample=False)
        return clean(self.proc.batch_decode(out[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0])

    def close(self) -> None:
        """Free the GPU so CLIP can load next (both at once is tight on 6 GB)."""
        del self.model
        self.torch.cuda.empty_cache()


def caption_rows(rows: list[dict], captioner, n_frames: int = 6, only_exportable: bool = True,
                 progress=None) -> list[dict]:
    """Caption clips in place. Returns the rows that got a new caption."""
    from .score import sample_frames
    todo = [r for r in rows if not r.get("caption_edited")
            and (not only_exportable or r["status"] == "keep" or r.get("review") == "accepted")]
    done = []
    for i, r in enumerate(todo):
        if progress:
            progress(i, len(todo), f"Writing a caption for {r['id']}")
        r.setdefault("caption_hint", r["caption"])
        r["caption_vlm"] = captioner.caption(sample_frames(r["clip"], n_frames))
        r["caption"] = merge(r["caption_hint"], r["caption_vlm"])
        r["caption_source"] = "vlm"
        done.append(r)
    return done


def realign(rows: list[dict], clip_model, n_frames: int = 8) -> None:
    """Re-score caption-frame alignment (CLIP) so weak captions get flagged. Only the VLM's own sentence
    is checked: the prefix comes from the title (place names, people) and is not a visual claim.
    Checking the whole caption flagged 20 of 71 real clips, mostly good captions with long place names."""
    from .score import sample_frames
    for r in rows:
        scores, _ = clip_model.score(sample_frames(r["clip"], n_frames), r.get("caption_vlm") or r["caption"])
        r["align"] = scores["align"]


def caption_manifest(path: Path, model: str | None = None, all_clips: bool = False, progress=None) -> list[dict]:
    """VLM captions -> free the VLM -> CLIP re-checks each new caption -> re-apply saved filters.
    Returns the rows that got a new caption."""
    from .clipmodel import Clip
    from .pipeline import apply_filters, load_filters
    from .util import read_manifest, write_manifest
    progress = progress or (lambda *a: None)
    rows = read_manifest(path)
    progress(0, 0, "Loading the caption model (first time: large download)")
    cap = Captioner(model or DEFAULT_MODEL)
    done = caption_rows(rows, cap, only_exportable=not all_clips, progress=progress)
    cap.close()
    if done:
        progress(len(done), len(done), "Checking the new captions against the video")
        realign(done, Clip())
    apply_filters(rows, load_filters(path))
    write_manifest(path, rows)
    return done
