"""The full suitability workflow: a pure function of a configuration and files."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from shapely.geometry.base import BaseGeometry

from . import candidates, mcda
from .grid import (
    EngineError,
    Grid,
    attribute_raster,
    distance_to,
    load_raster,
    load_vector,
    make_grid,
    presence,
    slope_degrees,
)

Progress = Callable[[int, str], None]


@dataclass
class Criterion:
    key: str
    name: str
    # distance | slope | raster | categorical | attribute | presence
    derivation: str
    criterion_type: str  # benefit | cost | constraint
    direction: str  # higher_better | lower_better | custom
    path: str
    kind: str  # vector | raster
    standardisation: dict | None = None
    exclusion: dict | None = None
    attribute: str | None = None
    weight: float | None = None


@dataclass
class Result:
    grid: Grid
    raw: dict[str, np.ndarray]
    scores: dict[str, np.ndarray]
    exclusions: dict[str, np.ndarray]
    labels: dict[str, list[str]]
    score: np.ndarray
    classes: np.ndarray
    excluded: np.ndarray
    weights: dict[str, float]
    statistics: dict
    candidates: list[dict]
    warnings: list[str] = field(default_factory=list)


def reach(c: Criterion) -> float:
    """The largest distance any of the criterion's rules mentions."""
    rule = c.standardisation or {}
    limits = [v for row in rule.get("classes", []) for v in (row.get("min"), row.get("max"))]
    limits += [rule.get("min"), rule.get("max"), (c.exclusion or {}).get("value")]
    return max((float(v) for v in limits if isinstance(v, (int, float))), default=0.0)


def derive(c: Criterion, grid: Grid) -> tuple[np.ndarray, list[str] | None]:
    """Turn a source dataset into the criterion's raw value raster."""
    need = {"distance": "vector", "presence": "vector", "attribute": "vector",
            "slope": "raster", "raster": "raster"}.get(c.derivation)
    if need and c.kind != need:
        raise EngineError(f"{c.name} needs a {need} dataset, but a {c.kind} dataset is assigned.")
    if c.derivation == "distance":
        return distance_to(c.path, grid, reach(c)), None
    if c.derivation == "presence":
        return presence(load_vector(c.path, grid), grid).astype("float32"), None
    if c.derivation == "slope":
        return slope_degrees(load_raster(c.path, grid), grid.resolution), None
    if c.derivation == "raster":
        return load_raster(c.path, grid), None
    if c.derivation == "categorical" and c.kind == "raster":
        return load_raster(c.path, grid, categorical=True), None
    if c.derivation in ("attribute", "categorical"):
        if not c.attribute:
            raise EngineError(f"{c.name} needs an attribute to read from its vector dataset.")
        return attribute_raster(load_vector(c.path, grid), c.attribute, grid)
    raise EngineError(f"Unknown derivation '{c.derivation}'.")


def run(study_area: BaseGeometry, criteria: list[Criterion], resolution: float, buffer_m: float = 2000,
        breaks: list[float] | None = None, candidate_min_area_ha: float = 10, candidate_min_class: int = 4,
        progress: Progress = lambda pct, stage: None) -> Result:
    weighted = [c for c in criteria if c.criterion_type != "constraint"]
    if not weighted:
        raise EngineError("At least one weighted criterion is required.")
    for c in criteria:
        if c.criterion_type == "constraint" and not c.exclusion:
            raise EngineError(f"{c.name} is a constraint but has no exclusion rule.")
        if c.criterion_type != "constraint" and (c.weight is None or not c.standardisation):
            raise EngineError(f"{c.name} needs both a weight and a standardisation rule.")
    w = mcda.normalise_weights([c.weight for c in weighted])
    weights = {c.key: float(v) for c, v in zip(weighted, w)}

    progress(5, "Building the analysis grid")
    grid = make_grid(study_area, resolution, buffer_m)
    raw, scores, exclusions, labels, warnings = {}, {}, {}, {}, []
    for k, c in enumerate(criteria):
        progress(10 + int(60 * k / len(criteria)), f"Processing {c.name}")
        try:
            values, names = derive(c, grid)
            values[~grid.mask] = np.nan
            raw[c.key] = values
            if names:
                labels[c.key] = names
            if c.exclusion:
                exclusions[c.key] = mcda.exclusion_mask(values, c.exclusion, names) & grid.mask
            if c.criterion_type != "constraint":
                scores[c.key] = mcda.standardise(values, c.standardisation, c.direction, names)
        except EngineError as exc:
            raise EngineError(f"{c.name}: {exc}") from exc
        gap = 100 * np.isnan(scores.get(c.key, values)[grid.mask]).mean()
        if gap > 0.05:
            warnings.append(f"{c.name} has no usable value for {gap:.1f}% of the study area; "
                            "those cells are NoData unless excluded.")

    progress(75, "Running the weighted overlay")
    score = mcda.weighted_overlay([scores[c.key] for c in weighted], w)
    # A cell whose constraint value is unknown cannot be declared suitable.
    for c in criteria:
        if c.exclusion:
            score[np.isnan(raw[c.key])] = np.nan
    excluded = np.zeros(grid.shape, dtype=bool)
    for m in exclusions.values():
        excluded |= m
    classes = mcda.classify(score, excluded, grid.mask, breaks)
    score[excluded | ~grid.mask] = np.nan
    stats = mcda.area_statistics(classes, grid.mask, grid.cell_area_m2)
    stats["study_area_polygon_km2"] = grid.study_area_m2 / 1e6
    stats["exclusions"] = [
        {"key": c.key, "name": c.name, "km2": float(exclusions[c.key].sum() * grid.cell_area_m2 / 1e6),
         "percent": float(100 * exclusions[c.key].sum() / grid.mask.sum())}
        for c in criteria if c.key in exclusions]

    progress(85, "Extracting candidate areas")
    found = candidates.extract(classes, score, grid, raw, candidate_min_class, candidate_min_area_ha)
    return Result(grid, raw, scores, exclusions, labels, score, classes, excluded, weights, stats, found, warnings)
