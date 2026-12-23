"""Turn a model's stated confidence into the accuracy actually observed on labels.

config/calibration.json is written by evaluation.calibrate. It applies only to the
model and prompt it was fitted on; after either changes it is ignored until refitted.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np

from etl.llm.base import load_prompt


def calibration_path() -> Path:
    return Path(os.environ.get("CALIBRATION_PATH", "config/calibration.json"))


def prompt_fingerprint() -> str:
    text = load_prompt("classification_prompt.txt").replace("\r\n", "\n")
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def load_calibration(model: str) -> dict | None:
    """Return the calibration for this model and the current prompt, if it is valid."""
    try:
        data = json.loads(calibration_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("model") != model or data.get("prompt") != prompt_fingerprint():
        return None
    return data


def review_threshold(default: float) -> float:
    """Raw confidence below which a signal needs review, fitted from labels if available."""
    try:
        model = json.loads(calibration_path().read_text(encoding="utf-8")).get("model", "")
    except (OSError, ValueError):
        return default
    fitted = (load_calibration(model) or {}).get("review_below")
    return default if fitted is None else float(fitted)


def apply_calibration(confidence: float, calibration: dict) -> float:
    return float(np.interp(confidence, calibration["x"], calibration["y"]))


def fit_isotonic(confidence: np.ndarray, correct: np.ndarray) -> tuple[list[float], list[float]]:
    """Fit a non-decreasing step curve with the pool-adjacent-violators algorithm."""
    levels = np.unique(confidence)
    blocks = [
        [float(correct[confidence == c].mean()), int((confidence == c).sum()), [float(c)]]
        for c in levels
    ]
    merged: list[list] = []
    for block in blocks:
        merged.append(block)
        while len(merged) > 1 and merged[-2][0] > merged[-1][0]:
            b, a = merged.pop(), merged.pop()
            n = a[1] + b[1]
            merged.append([(a[0] * a[1] + b[0] * b[1]) / n, n, a[2] + b[2]])
    xs = [x for m in merged for x in m[2]]
    ys = [round(m[0], 4) for m in merged for _ in m[2]]
    return xs, ys


def calibration_error(confidence: np.ndarray, correct: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error: average gap between confidence and accuracy."""
    slot = np.minimum((np.asarray(confidence) * bins).astype(int), bins - 1)
    return float(
        sum(
            abs(confidence[slot == b].mean() - correct[slot == b].mean()) * (slot == b).mean()
            for b in np.unique(slot)
        )
    )


def review_cutoff(confidence: np.ndarray, correct: np.ndarray, max_error: float) -> float:
    """Lowest confidence that can skip review while keeping expected error under max_error.

    Conformal risk control: the share of all signals that are both accepted without
    review and wrong stays below max_error on average, if future data resembles the
    labels. Returns 1.01 (review everything) when no cutoff qualifies.
    """
    n = len(confidence)
    for cutoff in np.unique(confidence):
        errors = int(((confidence >= cutoff) & (correct == 0)).sum())
        if (errors + 1) / (n + 1) <= max_error:
            return float(cutoff)
    return 1.01
