"""Weight sensitivity: alternative weightings compared with a preserved baseline."""
from __future__ import annotations

import numpy as np

from .mcda import NODATA_CLASS, classify, normalise_weights, weighted_overlay


def compare(scores: list[np.ndarray], weights: list[float], excluded: np.ndarray, mask: np.ndarray,
            breaks: list[float], base_score: np.ndarray, base_classes: np.ndarray):
    """Return (score, classes, difference) for an alternative weighting."""
    score = weighted_overlay(scores, weights)
    classes = classify(score, excluded, mask, breaks)
    difference = np.where(np.isin(classes, (0, NODATA_CLASS)), np.nan, score - base_score)
    return score, classes, difference.astype("float32")


def one_at_a_time(scores: list[np.ndarray], weights: list[float], excluded: np.ndarray, mask: np.ndarray,
                  breaks: list[float], base_classes: np.ndarray, change: float = 0.2):
    """Raise and lower each weight by ``change``, rescaling the others in proportion.

    Returns per-run changed-area percentages, and the share of runs in which each
    cell changes class (its instability, 0-1, NaN where not scored).
    """
    w = normalise_weights(weights)
    scored = mask & ~np.isin(base_classes, (0, NODATA_CLASS))
    changed_total = np.zeros(mask.shape, dtype="float32")
    runs = []
    for i in range(len(w)):
        for sign in (-1, 1):
            target = min(1.0, w[i] * (1 + sign * change))
            rest = 1 - w[i]
            alt = w * ((1 - target) / rest) if rest > 0 else w.copy()
            alt[i] = target if rest > 0 else 1.0
            classes = classify(weighted_overlay(scores, alt), excluded, mask, breaks)
            changed = scored & (classes != base_classes)
            changed_total += changed
            runs.append({"index": i, "change": sign * change, "weights": alt.tolist(),
                         "changed_percent": float(100 * changed.sum() / max(1, scored.sum()))})
    return runs, np.where(scored, changed_total / max(1, len(runs)), np.nan).astype("float32")
