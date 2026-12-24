"""Candidate areas: connected regions of suitable cells, never single pixels."""
from __future__ import annotations

import numpy as np
from rasterio.features import shapes
from scipy.ndimage import label
from shapely.geometry import shape
from shapely.ops import unary_union

from .grid import Grid
from .mcda import CLASSES


def extract(classes: np.ndarray, score: np.ndarray, grid: Grid, layers: dict[str, np.ndarray],
            min_class: int = 4, min_area_ha: float = 10, limit: int = 50) -> list[dict]:
    """Group 4-connected cells of class >= ``min_class``; rank by mean score, then area."""
    wanted = (classes >= min_class) & (classes <= 4) & grid.mask
    labels, count = label(wanted)
    if not count:
        return []
    sizes = np.bincount(labels.ravel())
    min_cells = max(2, int(np.ceil(min_area_ha * 1e4 / grid.cell_area_m2)))
    keep = [k for k in range(1, count + 1) if sizes[k] >= min_cells]
    if not keep:
        return []
    flat = labels.ravel()
    totals = np.bincount(flat, weights=np.where(wanted, score, 0).ravel())
    keep.sort(key=lambda k: (-round(totals[k] / sizes[k], 6), -sizes[k], k))
    keep = keep[:limit]
    selected = np.where(np.isin(labels, keep), labels, 0).astype("int32")
    parts: dict[int, list] = {}
    for geom, value in shapes(selected, mask=selected > 0, transform=grid.transform):
        parts.setdefault(int(value), []).append(shape(geom))

    out = []
    for rank, k in enumerate(keep, 1):
        cells = labels == k
        geom = unary_union(parts[k])
        mean = float(score[cells].mean())
        code = int(np.bincount(classes[cells]).argmax())
        values = {}
        for key, layer in layers.items():
            v = layer[cells]
            v = v[np.isfinite(v)]
            if v.size:
                values[key] = {"mean": float(v.mean()), "min": float(v.min()), "max": float(v.max())}
        out.append({
            "label": f"CA-{rank:02d}", "rank": rank, "geometry": geom,
            "area_ha": float(sizes[k] * grid.cell_area_m2 / 1e4), "mean_score": mean,
            "min_score": float(score[cells].min()), "max_score": float(score[cells].max()),
            "suitability_class": CLASSES[code][1],
            # 1 for a circle; low values are ribbons that are hard to develop.
            "compactness": float(4 * np.pi * geom.area / geom.length ** 2),
            "criterion_values": values,
        })
    return out
