"""Standardisation, exclusion, weighted linear combination and classification."""
from __future__ import annotations

import numpy as np

from .grid import EngineError

SCORE_MIN, SCORE_MAX = 1.0, 5.0
NODATA_CLASS = 255
# Checked for red-green colour-vision separation between neighbouring classes.
CLASSES = {
    4: ("highly_suitable", "Highly suitable", "#0B5A40"),
    3: ("moderately_suitable", "Moderately suitable", "#45A583"),
    2: ("marginally_suitable", "Marginally suitable", "#F3C552"),
    1: ("unsuitable", "Unsuitable", "#D9622F"),
    0: ("excluded", "Excluded", "#B4BCB6"),
}
DEFAULT_BREAKS = [2.0, 3.0, 4.0]


def check_classes(classes: list[dict], direction: str) -> None:
    """Validate a class table: contiguous, ascending and matching the direction.

    Each class covers ``min <= value < max``; null means unbounded.
    """
    if not classes:
        raise EngineError("At least one threshold class is required.")
    for k, row in enumerate(classes):
        lo, hi = row.get("min"), row.get("max")
        if not SCORE_MIN <= float(row["score"]) <= SCORE_MAX:
            raise EngineError("Class scores must be between 1 and 5.")
        if lo is not None and hi is not None and lo >= hi:
            raise EngineError(f"Class {k + 1}: the minimum must be below the maximum.")
        if k and (lo is None or classes[k - 1].get("max") != lo):
            raise EngineError(f"Class {k + 1} must start where class {k} ends.")
    scores = [float(r["score"]) for r in classes]
    if direction == "higher_better" and scores != sorted(scores):
        raise EngineError("For a higher-is-better criterion, scores must not fall as values rise.")
    if direction == "lower_better" and scores != sorted(scores, reverse=True):
        raise EngineError("For a lower-is-better criterion, scores must not rise as values rise.")


def standardise(values: np.ndarray, spec: dict, direction: str,
                labels: list[str] | None = None) -> np.ndarray:
    """Convert raw values to the 1-5 scale. Values no rule covers become NaN."""
    method = spec.get("method")
    out = np.full(values.shape, np.nan, dtype="float32")
    valid = np.isfinite(values)
    if method == "classes":
        check_classes(spec["classes"], direction)
        for row in spec["classes"]:
            lo = -np.inf if row.get("min") is None else row["min"]
            hi = np.inf if row.get("max") is None else row["max"]
            out[valid & (values >= lo) & (values < hi)] = row["score"]
    elif method == "linear":
        lo, hi = float(spec["min"]), float(spec["max"])
        if lo >= hi:
            raise EngineError("Linear standardisation needs min < max.")
        if direction not in ("higher_better", "lower_better"):
            raise EngineError("Linear standardisation needs a higher- or lower-is-better direction.")
        t = np.clip((values - lo) / (hi - lo), 0, 1)
        if direction == "lower_better":
            t = 1 - t
        out[valid] = (SCORE_MIN + t * (SCORE_MAX - SCORE_MIN))[valid]
    elif method == "categorical":
        for key, score in spec["scores"].items():
            if not SCORE_MIN <= float(score) <= SCORE_MAX:
                raise EngineError("Category scores must be between 1 and 5.")
            code = category_code(key, labels)
            if code is not None:
                out[valid & (values == code)] = score
    else:
        raise EngineError(f"Unknown standardisation method '{method}'.")
    return out


def category_code(key: str, labels: list[str] | None) -> float | None:
    if labels is not None:
        return float(labels.index(key)) if key in labels else None
    try:
        return float(key)
    except ValueError as exc:
        raise EngineError(f"Category '{key}' must be numeric for this dataset.") from exc


def exclusion_mask(values: np.ndarray, rule: dict, labels: list[str] | None = None) -> np.ndarray:
    """Cells excluded by a rule. NoData is never excluded by the rule itself."""
    op, target = rule["op"], rule.get("value")
    if op == "inside":
        return values == 1
    if op == "in":
        codes = [c for c in (category_code(str(v), labels) for v in target) if c is not None]
        return np.isin(values, codes)
    ops = {"lt": np.less, "lte": np.less_equal, "gt": np.greater, "gte": np.greater_equal}
    if op not in ops:
        raise EngineError(f"Unknown exclusion operator '{op}'.")
    with np.errstate(invalid="ignore"):
        return ops[op](values, float(target)) & np.isfinite(values)


def normalise_weights(weights: list[float]) -> np.ndarray:
    w = np.asarray(weights, dtype="float64")
    if w.size == 0 or not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise EngineError("Weights must be non-negative numbers with a positive total.")
    return w / w.sum()


def weighted_overlay(scores: list[np.ndarray], weights: list[float]) -> np.ndarray:
    """S = sum(w_i * x_i). NoData in any criterion gives NoData in the result."""
    if len(scores) != len(weights):
        raise EngineError("Each scored criterion needs exactly one weight.")
    w = normalise_weights(weights)
    total = np.zeros(scores[0].shape, dtype="float64")
    for layer, weight in zip(scores, w):
        if layer.shape != total.shape:
            raise EngineError("Criterion rasters are not aligned.")
        total += weight * layer
    return total.astype("float32")


def classify(score: np.ndarray, excluded: np.ndarray, mask: np.ndarray,
             breaks: list[float] | None = None) -> np.ndarray:
    """Class codes 1-4, 0 for excluded, 255 for NoData. Exclusion wins over all."""
    breaks = breaks or DEFAULT_BREAKS
    if len(breaks) != 3 or list(breaks) != sorted(set(breaks)):
        raise EngineError("Classification needs three ascending break values.")
    out = np.full(score.shape, NODATA_CLASS, dtype="uint8")
    ok = np.isfinite(score)
    # Rounding stops float noise pushing a score of exactly 4.0 below its break.
    out[ok] = (np.digitize(np.round(score[ok].astype("float64"), 5), breaks) + 1).astype("uint8")
    out[excluded] = 0
    out[~mask] = NODATA_CLASS
    return out


def area_statistics(classes: np.ndarray, mask: np.ndarray, cell_area_m2: float) -> dict:
    """Area by class. Percentages are of all study-area cells, including NoData."""
    total = int(mask.sum())

    def row(count: int) -> dict:
        m2 = count * cell_area_m2
        return {"cells": count, "km2": m2 / 1e6, "hectares": m2 / 1e4,
                "percent": 100 * count / total if total else 0.0}

    rows = [{"code": code, "key": key, "label": label, "color": color,
             **row(int(((classes == code) & mask).sum()))}
            for code, (key, label, color) in CLASSES.items()]
    return {"total": row(total), "classes": rows,
            "nodata": row(int(((classes == NODATA_CLASS) & mask).sum()))}
