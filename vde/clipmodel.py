"""One CLIP ViT-L/14 model for three jobs: aesthetic score, caption alignment, dedup.

Aesthetic head: LAION "aesthetic-predictor" linear layer (MIT), trained on CLIP-L/14 features.
"""
import urllib.request
from pathlib import Path

import numpy as np
import open_clip
import torch
from PIL import Image

AESTHETIC_URL = ("https://github.com/LAION-AI/aesthetic-predictor/raw/main/"
                 "sa_0_4_vit_l_14_linear.pth")
CACHE = Path.home() / ".cache" / "vde"


class Clip:
    def __init__(self, device: str | None = None):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        model, _, self.preprocess = open_clip.create_model_and_transforms("ViT-L-14-quickgelu", pretrained="openai")
        self.model = model.to(self.device, dtype).eval()
        self.dtype = dtype
        self.tokenizer = open_clip.get_tokenizer("ViT-L-14")
        self.head = torch.nn.Linear(768, 1)
        self.head.load_state_dict(torch.load(self._aesthetic_weights(), map_location="cpu"))
        self.head = self.head.to(self.device).eval()

    @staticmethod
    def _aesthetic_weights() -> Path:
        path = CACHE / "sa_0_4_vit_l_14_linear.pth"
        if not path.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(AESTHETIC_URL, path)
        return path

    @torch.no_grad()
    def embed_images(self, frames: list[np.ndarray]) -> np.ndarray:
        x = torch.stack([self.preprocess(Image.fromarray(f)) for f in frames]).to(self.device, self.dtype)
        e = self.model.encode_image(x).float()
        return torch.nn.functional.normalize(e, dim=-1).cpu().numpy()

    @torch.no_grad()
    def embed_text(self, texts: list[str]) -> np.ndarray:
        e = self.model.encode_text(self.tokenizer(texts).to(self.device)).float()
        return torch.nn.functional.normalize(e, dim=-1).cpu().numpy()

    @torch.no_grad()
    def aesthetic(self, frame_embs: np.ndarray) -> float:
        """LAION score, roughly 1..10. Mean over the sampled frames."""
        return float(self.head(torch.from_numpy(frame_embs).to(self.device)).mean())

    def score(self, frames: list[np.ndarray], caption: str) -> tuple[dict, np.ndarray]:
        """Return ({aesthetic, align}, clip_embedding). align = mean text-frame cosine."""
        embs = self.embed_images(frames)
        align = float((embs @ self.embed_text([caption])[0]).mean()) if caption else None
        clip_emb = embs.mean(0)
        clip_emb /= np.linalg.norm(clip_emb)
        return {"aesthetic": round(self.aesthetic(embs), 3),
                "align": None if align is None else round(align, 4)}, clip_emb


def find_duplicates(embs: np.ndarray, threshold: float = 0.95) -> dict[int, int]:
    """Map index -> earlier index it duplicates (cosine >= threshold). First copy is kept."""
    sims = embs @ embs.T
    dup = {}
    for i in range(len(embs)):
        for j in range(i):
            if j not in dup and sims[i, j] >= threshold:
                dup[i] = j
                break
    return dup
