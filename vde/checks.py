"""Two clip checks: sideways video and burned-in text (subtitles, titles, watermarks, dates).

Calibrated on 8 + 55 Wikimedia Commons videos (18 + 390 clips), each flagged video checked by eye:
- sideways (CLIP): real sideways / steeply rolled videos 0.45-0.71; upright clips go up to 0.29
  (cats, waterfalls), so the default drop threshold is 0.35. Mildly sideways shots can slip through:
  only about half of synthetic 90-degree turns score above 0.35. Top-down views score ~0.
- text_overlay (OpenCV DB + PP-OCRv3): only text that stays in the same place in most frames counts, and
  only long thin boxes (text lines): without that rule 11 of 16 flagged real videos were blobs on fur,
  rocks or carpet. After it: 0 of those 11, every real overlay video still caught (subtitles, credits,
  infographics), 12/14 small synthetic corner years. Known false positive: lit windows in a static night
  shot. CLIP zero-shot reached only 68% on text, so a real text detector is used.
"""
import urllib.request

import cv2
import numpy as np

from .clipmodel import CACHE

TEXT_MODEL_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/text_detection_ppocr/"
                  "text_detection_en_ppocrv3_2023may.onnx")  # Apache-2.0, 2.4 MB
UPRIGHT_PROMPTS = ["a photo", "a sideways photo rotated 90 degrees"]


def sideways_score(clip_model, frames: list[np.ndarray]) -> float:
    """How much more 'upright' CLIP finds the frames after turning them 90 degrees (either way).
    > 0 means a turned copy looks more natural than the original: the video is probably sideways."""
    if not hasattr(clip_model, "_upright_text"):
        clip_model._upright_text = clip_model.embed_text(UPRIGHT_PROMPTS)

    def p_upright(fs):
        logits = 100 * clip_model.embed_images(fs) @ clip_model._upright_text.T
        e = np.exp(logits - logits.max(1, keepdims=True))
        return float((e[:, 0] / e.sum(1)).mean())

    base = p_upright(frames)
    turned = max(p_upright([np.ascontiguousarray(np.rot90(f, k)) for f in frames]) for k in (1, 3))
    return round(turned - base, 4)


class TextDetector:
    WIDTH = 736  # model input width; height is scaled to keep the aspect ratio (multiple of 32)

    def __init__(self):
        path = CACHE / "text_detection_en_ppocrv3_2023may.onnx"
        if not path.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(TEXT_MODEL_URL, path)
        self.net = cv2.dnn_TextDetectionModel_DB(cv2.dnn.readNet(str(path)))
        self.net.setBinaryThreshold(0.3)
        self.net.setPolygonThreshold(0.5)
        self.net.setUnclipRatio(2.0)
        self.net.setMaxCandidates(200)

    def _mask(self, frame: np.ndarray) -> np.ndarray:
        h = max(32, round(frame.shape[0] * self.WIDTH / frame.shape[1] / 32) * 32)
        img = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_RGB2BGR), (self.WIDTH, h))
        self.net.setInputParams(1.0 / 255.0, (self.WIDTH, h), (122.67891434, 116.66876762, 104.00698793))
        boxes, _ = self.net.detect(img)
        mask = np.zeros((h, self.WIDTH), np.uint8)
        lines = [b for b in boxes if self._is_text_line(b, h)]
        if lines:
            cv2.fillPoly(mask, [np.int32(b) for b in lines], 1)
        return mask

    @staticmethod
    def _is_text_line(box, frame_h: int) -> bool:
        """Text lines are long and thin. The detector also returns big square-ish blobs on fur,
        rocks and carpet in static shots (found on 55 real Commons videos): drop those."""
        (_, _), (w, h), _ = cv2.minAreaRect(np.float32(box))
        long, short = max(w, h), min(w, h)
        return short > 0 and long >= 2 * short and short <= 0.12 * frame_h

    def text_overlay(self, frames: list[np.ndarray]) -> float:
        """Share of the frame covered by text found at the same place in >= 75% of the frames."""
        masks = [self._mask(f) for f in frames]
        return round(float((np.mean(masks, 0) >= 0.75).mean()), 5)
