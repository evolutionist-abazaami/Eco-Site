"""Running analyses in the background, and reading their stored rasters."""
from __future__ import annotations

import hashlib
import logging
import threading
import time
import uuid
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from shapely.geometry import MultiPolygon, mapping, shape
from sqlalchemy import func, select, text, update

from ..db import Analysis, Candidate, session_for
from ..engine import mcda, sensitivity
from ..engine.grid import EngineError, Grid
from ..engine.pipeline import Criterion, Result, run
from . import storage

log = logging.getLogger("ecosite.runner")


def folder(analysis_id) -> Path:
    return storage.path(f"analyses/{analysis_id}")


def write_tif(path: Path, bands: dict[str, np.ndarray], grid: Grid, dtype: str, nodata, colormap=None, **tags) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", width=grid.width, height=grid.height, count=len(bands), dtype=dtype,
                       crs=grid.crs.to_wkt(), transform=grid.transform, nodata=nodata, compress="deflate",
                       tiled=True, blockxsize=256, blockysize=256, interleave="band") as dst:
        for k, (name, data) in enumerate(bands.items(), 1):
            dst.write(data.astype(dtype), k)
            dst.set_band_description(k, name)
        if colormap:
            dst.write_colormap(1, colormap)
        dst.update_tags(SOFTWARE="Ecosite", **tags)


def read_bands(path: Path) -> tuple[dict[str, np.ndarray], rasterio.Affine, rasterio.CRS]:
    with rasterio.open(storage.fetch(path)) as src:
        return {n: src.read(k) for k, n in enumerate(src.descriptions, 1)}, src.transform, src.crs


def digest(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


CLASS_COLORMAP = {code: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) + (255,)
                  for code, (_, _, c) in mcda.CLASSES.items()}


def execute(analysis_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Run one claimed analysis as the user who queued it."""
    def report(progress: int, stage: str, status: str = "processing") -> None:
        with session_for(user_id) as db:
            db.execute(update(Analysis).where(Analysis.id == analysis_id).values(
                progress=progress, stage=stage, status=status, heartbeat_at=func.now()))
            db.commit()

    def fail(message: str) -> None:
        with session_for(user_id) as db:
            db.execute(update(Analysis).where(Analysis.id == analysis_id).values(
                status="failed", error=message, completed_at=func.now()))
            db.commit()

    try:
        with session_for(user_id) as db:
            analysis = db.get(Analysis, analysis_id)
            if analysis is None:
                return
            cfg = analysis.configuration
        report(2, "Checking dataset integrity", "preparing")
        specs = []
        for c in cfg["criteria"]:
            d = c["dataset"]
            source = storage.fetch(storage.path(d["processed_key"]))
            if not source.exists():
                raise EngineError(f"The dataset for {c['name']} has been deleted.")
            if storage.sha256(d["processed_key"]) != d["processed_sha256"]:
                raise EngineError(f"The dataset for {c['name']} changed after this analysis was configured. Create a new analysis.")
            specs.append(Criterion(key=c["code"], name=c["name"], derivation=c["derivation"],
                                   criterion_type=c["criterion_type"], direction=c["direction"], path=str(source),
                                   kind=d["kind"], standardisation=c["standardisation"], exclusion=c["exclusion"],
                                   attribute=c["attribute"], weight=c["weight"]))
        p, started = cfg["processing"], time.perf_counter()
        result = run(shape(cfg["study_area"]), specs, p["resolution_m"], p["buffer_m"], p["breaks"],
                     p["candidate_min_area_ha"], p["candidate_min_class"], report)
        report(92, "Saving outputs")
        save(analysis_id, user_id, cfg, result, time.perf_counter() - started)
    except EngineError as exc:
        fail(str(exc))
    except Exception:
        log.exception("Analysis %s failed", analysis_id)
        fail("An unexpected processing error occurred. The details are in the server log.")


def save(analysis_id, user_id, cfg: dict, r: Result, seconds: float) -> None:
    out, tags = folder(analysis_id), {"ANALYSIS_ID": str(analysis_id)}
    if any(c["dataset"]["is_synthetic"] for c in cfg["criteria"]):
        tags["WARNING"] = "DEMONSTRATION DATA: derived from synthetic datasets, not research findings"
    write_tif(out / "suitability.tif", {"suitability": r.score}, r.grid, "float32", np.nan, **tags)
    write_tif(out / "classes.tif", {"classes": r.classes}, r.grid, "uint8", mcda.NODATA_CLASS, CLASS_COLORMAP,
              CLASSES=", ".join(f"{k}={v[1]}" for k, v in mcda.CLASSES.items()), **tags)
    write_tif(out / "raw.tif", r.raw, r.grid, "float32", np.nan, **tags)
    write_tif(out / "scores.tif", r.scores, r.grid, "float32", np.nan, **tags)
    write_tif(out / "masks.tif", {"study_area": r.grid.mask, "excluded": r.excluded, **r.exclusions}, r.grid, "uint8", None)
    storage.publish(f"analyses/{analysis_id}")

    geoms = [c["geometry"] for c in r.candidates]
    lonlat = gpd.GeoSeries(geoms, crs=r.grid.crs).to_crs(4326) if geoms else []
    summary = {
        "statistics": r.statistics, "weights": r.weights, "labels": r.labels, "warnings": r.warnings,
        "grid": {"crs": f"EPSG:{r.grid.crs.to_epsg()}", "crs_name": r.grid.crs.name, "resolution_m": r.grid.resolution,
                 "width": r.grid.width, "height": r.grid.height, "cell_area_m2": r.grid.cell_area_m2},
        "score_range": [float(np.nanmin(r.score)), float(np.nanmax(r.score))] if np.isfinite(r.score).any() else None,
        "mean_score": float(np.nanmean(r.score)) if np.isfinite(r.score).any() else None,
        "checksums": {"suitability": digest(r.score), "classes": digest(r.classes)},
        "candidate_count": len(r.candidates), "processing_seconds": round(seconds, 2),
    }
    with session_for(user_id) as db:
        db.query(Candidate).filter(Candidate.analysis_id == analysis_id).delete()
        for c, geom in zip(r.candidates, lonlat):
            point = geom.representative_point()
            db.add(Candidate(
                analysis_id=analysis_id, label=c["label"], rank=c["rank"], area_ha=c["area_ha"], mean_score=c["mean_score"],
                geom=mapping(geom if geom.geom_type == "MultiPolygon" else MultiPolygon([geom])),
                suitability_class=c["suitability_class"],
                properties={"min_score": c["min_score"], "max_score": c["max_score"], "compactness": c["compactness"],
                            "criterion_values": c["criterion_values"], "location": [point.x, point.y]}))
        db.execute(update(Analysis).where(Analysis.id == analysis_id).values(
            status="completed", progress=100, stage="Completed", results=summary, error=None, completed_at=func.now()))
        db.commit()


# Reading stored results ----------------------------------------------------
def inspect_point(analysis: Analysis, lon: float, lat: float) -> dict:
    """Explain one location: raw values, scores, contributions and exclusions."""
    out = folder(analysis.id)
    with rasterio.open(storage.fetch(out / "suitability.tif")) as src:
        xs, ys = rasterio.warp.transform("EPSG:4326", src.crs, [lon], [lat])
        row, col = src.index(xs[0], ys[0])
        if not (0 <= row < src.height and 0 <= col < src.width):
            return {"inside": False}
    window = rasterio.windows.Window(col, row, 1, 1)

    def pixel(name: str) -> dict[str, float | None]:
        with rasterio.open(storage.fetch(out / name)) as src:
            values = src.read(window=window)[:, 0, 0]
            return {n: (float(v) if np.isfinite(v) else None) for n, v in zip(src.descriptions, values)}

    masks = pixel("masks.tif")
    if not masks["study_area"]:
        return {"inside": False}
    raw, scores = pixel("raw.tif"), pixel("scores.tif")
    code = int(pixel("classes.tif")["classes"])
    weights, labels = analysis.results["weights"], analysis.results["labels"]
    rows = []
    for c in analysis.configuration["criteria"]:
        key = c["code"]
        value, score, weight = raw.get(key), scores.get(key), weights.get(key)
        rows.append({"code": key, "name": c["name"], "unit": c["unit"], "type": c["criterion_type"], "value": value,
                     "label": labels[key][int(value)] if key in labels and value is not None else None,
                     "score": score, "weight": weight,
                     "contribution": None if score is None or weight is None else score * weight,
                     "excludes": bool(masks.get(key)), "exclusion": c["exclusion"]})
    known = mcda.CLASSES.get(code)
    return {"inside": True, "score": pixel("suitability.tif")["suitability"], "class_code": code,
            "class_label": known[1] if known else "No data", "color": known[2] if known else None, "criteria": rows}


def _stack(analysis: Analysis):
    out = folder(analysis.id)
    scores, transform, crs = read_bands(out / "scores.tif")
    masks, _, _ = read_bands(out / "masks.tif")
    raw, _, _ = read_bands(out / "raw.tif")
    base = read_bands(out / "suitability.tif")[0]["suitability"]
    classes = read_bands(out / "classes.tif")[0]["classes"]
    # Cells with an unknown constraint value stay NoData under every weighting.
    unknown = np.zeros(base.shape, bool)
    for c in analysis.configuration["criteria"]:
        if c["exclusion"]:
            unknown |= np.isnan(raw[c["code"]])
    for layer in scores.values():
        layer[unknown] = np.nan
    mask = masks["study_area"].astype(bool)
    g = analysis.results["grid"]
    grid = Grid(crs, transform, g["width"], g["height"], g["resolution_m"], mask, 0.0)
    return scores, masks["excluded"].astype(bool), mask, base, classes, grid


def scenario(analysis: Analysis, run_id: uuid.UUID, weights: dict[str, float]) -> dict:
    """Recalculate with other weights. The baseline files are never modified."""
    scores, excluded, mask, base, base_classes, grid = _stack(analysis)
    keys = list(scores)
    w = mcda.normalise_weights([weights[k] for k in keys])
    _, classes, difference = sensitivity.compare(
        list(scores.values()), list(w), excluded, mask, analysis.configuration["processing"]["breaks"], base, base_classes)
    out = folder(analysis.id) / "sensitivity" / str(run_id)
    write_tif(out / "classes.tif", {"classes": classes}, grid, "uint8", mcda.NODATA_CLASS, CLASS_COLORMAP)
    write_tif(out / "difference.tif", {"difference": difference}, grid, "float32", np.nan)
    storage.publish(storage.key_of(out))
    scored = mask & ~np.isin(base_classes, (0, mcda.NODATA_CLASS))
    codes = [4, 3, 2, 1]
    change = [[int((scored & (base_classes == a) & (classes == b)).sum()) for b in codes] for a in codes]
    finite = difference[np.isfinite(difference)]
    return {"weights": dict(zip(keys, map(float, w))),
            "statistics": mcda.area_statistics(classes, mask, grid.cell_area_m2),
            "transition": {"classes": [mcda.CLASSES[c][1] for c in codes], "cells": change},
            "changed_percent": float(100 * (scored & (classes != base_classes)).sum() / max(1, scored.sum())),
            "difference": {"min": float(finite.min()), "max": float(finite.max()), "mean": float(finite.mean())} if finite.size else None}


def one_at_a_time(analysis: Analysis, run_id: uuid.UUID, change: float) -> dict:
    scores, excluded, mask, _, base_classes, grid = _stack(analysis)
    keys = list(scores)
    runs, instability = sensitivity.one_at_a_time(
        list(scores.values()), [analysis.results["weights"][k] for k in keys], excluded, mask,
        analysis.configuration["processing"]["breaks"], base_classes, change)
    out = folder(analysis.id) / "sensitivity" / str(run_id)
    write_tif(out / "instability.tif", {"instability": instability}, grid, "float32", np.nan)
    storage.publish(storage.key_of(out))
    finite = instability[np.isfinite(instability)]
    return {"runs": [{**r, "code": keys[r["index"]]} for r in runs],
            "stable_percent": float(100 * (finite == 0).mean()) if finite.size else None,
            "unstable_percent": float(100 * (finite > 0).mean()) if finite.size else None,
            "max_instability": float(finite.max()) if finite.size else None}


# Worker --------------------------------------------------------------------
def work_once() -> bool:
    """Claim and run one queued analysis. Returns False when the queue is empty."""
    with session_for(None) as db:
        job = db.execute(select(text("analysis_id, user_id")).select_from(text("claim_analysis()"))).first()
        db.commit()
    if job is None:
        return False
    execute(uuid.UUID(str(job[0])), uuid.UUID(str(job[1])))
    return True


def work_forever(stop: threading.Event, poll: float = 1.0) -> None:
    while not stop.is_set():
        try:
            if work_once():
                continue
        except Exception:
            log.exception("The worker could not reach the queue")
            stop.wait(5)
        stop.wait(poll)
