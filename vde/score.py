"""Cheap CPU scores (OpenCV). Every score is stored; filtering happens later."""
from pathlib import Path

import cv2
import numpy as np


def sample_frames(video: Path, n: int = 8) -> list[np.ndarray]:
    """n frames spread evenly over the clip, as RGB arrays."""
    cap = cv2.VideoCapture(str(video))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = []
    for idx in np.linspace(0, max(total - 1, 0), num=min(n, max(total, 1))).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, frame = cap.read()
        if ok:
            frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    cap.release()
    return frames


def _gray640(frame: np.ndarray) -> np.ndarray:
    """Gray, resized to 640 px wide, so scores don't depend on the clip's resolution."""
    g = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    return cv2.resize(g, (640, max(1, round(g.shape[0] * 640 / g.shape[1]))), interpolation=cv2.INTER_AREA)


def motion_score(video: Path, n: int = 8) -> float:
    """Mean absolute change between neighbouring frames (frame i vs i+1), 0..1. 0 = static.
    Neighbouring frames measure speed of movement, not how much a scene changes over 10 s."""
    cap = cv2.VideoCapture(str(video))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    diffs = []
    for idx in np.linspace(0, max(total - 2, 0), num=min(n, max(total - 1, 1))).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok1, a = cap.read()
        ok2, b = cap.read()
        if ok1 and ok2:
            ga, gb = (_gray640(cv2.cvtColor(f, cv2.COLOR_BGR2RGB)).astype(np.int16) for f in (a, b))
            diffs.append(np.abs(ga - gb).mean() / 255)
    cap.release()
    return round(float(np.mean(diffs)), 4) if diffs else 0.0


def cheap_scores(frames: list[np.ndarray]) -> dict:
    """sharpness: Laplacian variance at 640 px wide (higher = sharper).
    brightness: mean gray level, 0..1."""
    grays = [_gray640(f) for f in frames]
    sharp = float(np.mean([cv2.Laplacian(g, cv2.CV_64F).var() for g in grays]))
    bright = float(np.mean([g.mean() / 255 for g in grays]))
    return {"sharpness": round(sharp, 2), "brightness": round(bright, 3)}
