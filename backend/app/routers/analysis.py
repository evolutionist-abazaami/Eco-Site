"""Analyses: configuration, execution, results, sensitivity and exports."""
import base64
import csv
import io
import json
import uuid

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from ..config import settings
from ..db import (
    CRITERION_COLUMNS,
    AHPConfiguration,
    Analysis,
    Candidate,
    Dataset,
    SensitivityRun,
    WorkspaceCriterion,
    audit,
)
from ..schemas import AnalysisIn, OneAtATimeIn, ScenarioIn
from ..security import Db, User, analysis_or_404, workspace_or_404
from ..services import render, runner, storage

router = APIRouter(prefix="/analysis", tags=["Analysis"])


def summary(a: Analysis) -> dict:
    return {k: getattr(a, k) for k in ("id", "workspace_id", "name", "objective", "status", "progress", "stage", "error",
                                       "uses_synthetic", "created_at", "queued_at", "completed_at")}


@router.get("")
def list_analyses(db: Db, workspace_id: uuid.UUID | None = None):
    q = select(Analysis).order_by(Analysis.created_at.desc()).limit(200)
    if workspace_id:
        workspace_or_404(db, workspace_id)
        q = q.where(Analysis.workspace_id == workspace_id)
    return [summary(a) | {"statistics": a.results["statistics"] if a.results else None} for a in db.scalars(q)]


@router.post("", status_code=201)
def create_analysis(body: AnalysisIn, db: Db, user: User):
    """Freeze the full configuration, so later edits cannot change this analysis."""
    ws = workspace_or_404(db, body.workspace_id, edit=True)
    if not ws.study_area:
        raise HTTPException(422, "Define the study area first.")
    config = db.get(AHPConfiguration, body.ahp_configuration_id)
    if not config or config.workspace_id != ws.id:
        raise HTTPException(422, "Choose an AHP configuration from this workspace.")
    if not config.results["is_consistent"] and not body.accept_inconsistent:
        raise HTTPException(422, f"The consistency ratio is {config.results['consistency_ratio']:.3f}. Revise the comparisons, or accept the inconsistency explicitly.")
    rows = {c.code: c for c in db.scalars(select(WorkspaceCriterion).where(WorkspaceCriterion.workspace_id == ws.id))}
    weights = dict(zip(config.criteria_codes, config.results["weights"]))
    criteria, problems, synthetic = [], [], False
    chosen = [(code, False) for code in config.criteria_codes] + [(code, True) for code in dict.fromkeys(body.constraint_codes)]
    for code, as_constraint in chosen:
        c = rows.get(code)
        if c is None:
            problems.append(f"{code} no longer exists in the workspace.")
            continue
        if (c.criterion_type == "constraint") != as_constraint:
            problems.append(f"{c.name} is {'not a constraint' if as_constraint else 'a constraint and cannot be weighted'}.")
            continue
        if not c.is_active:
            problems.append(f"{c.name} is inactive.")
            continue
        d = db.get(Dataset, c.dataset_id) if c.dataset_id else None
        if d is None:
            problems.append(f"{c.name} has no dataset.")
        elif d.status != "ready":
            problems.append(f"The dataset for {c.name} has not passed validation.")
        else:
            synthetic |= d.is_synthetic
            criteria.append({**{k: getattr(c, k) for k in CRITERION_COLUMNS}, "weight": weights.get(code), "dataset": {
                "id": str(d.id), "name": d.name, "kind": d.kind, "crs": d.crs, "processed_key": d.processed_key, "sha256": d.sha256,
                "processed_sha256": d.meta["processed_sha256"], "data_source": d.data_source, "licence": d.licence,
                "acquisition_date": d.acquisition_date.isoformat() if d.acquisition_date else None, "is_synthetic": d.is_synthetic}})
    if problems:
        raise HTTPException(422, " ".join(problems))
    a = Analysis(workspace_id=ws.id, created_by=user.id, name=body.name, objective=body.objective, uses_synthetic=synthetic, configuration={
        "study_area": ws.study_area, "study_area_source": ws.study_area_source, "criteria": criteria,
        "processing": body.processing.model_dump(mode="json"),
        "ahp": {"id": str(config.id), "name": config.name, "criteria_codes": config.criteria_codes, "results": config.results,
                "expert_source": config.expert_source, "notes": config.notes}})
    db.add(a)
    db.flush()
    audit(db, "analysis.created", "analysis", a.id, name=a.name)
    db.commit()
    db.refresh(a)
    return summary(a) | {"configuration": a.configuration}


@router.get("/{analysis_id}")
def get_analysis(analysis_id: uuid.UUID, db: Db):
    a = analysis_or_404(db, analysis_id)
    can_edit = db.scalar(select(func.can_edit_workspace(a.workspace_id)))
    return summary(a) | {"configuration": a.configuration, "can_edit": can_edit}


@router.delete("/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: uuid.UUID, db: Db):
    a = analysis_or_404(db, analysis_id, edit=True)
    if a.status in ("preparing", "processing"):
        raise HTTPException(409, "Wait for the analysis to finish before deleting it.")
    audit(db, "analysis.deleted", "analysis", a.id, name=a.name)
    db.query(Analysis).filter(Analysis.id == a.id).delete()
    db.commit()
    storage.delete(f"analyses/{analysis_id}")


@router.post("/{analysis_id}/run", status_code=202)
def run_analysis(analysis_id: uuid.UUID, db: Db):
    a = analysis_or_404(db, analysis_id, edit=True)
    changed = db.query(Analysis).filter(Analysis.id == a.id, Analysis.status.in_(("draft", "failed"))).update(
        {"status": "pending", "progress": 0, "stage": "Waiting for a worker", "error": None, "queued_at": func.now()})
    if not changed:
        raise HTTPException(409, "This analysis is already queued, running or completed. Create a new analysis to change it.")
    audit(db, "analysis.queued", "analysis", a.id)
    db.commit()
    if settings.inline_jobs:
        # Someone else's job may be first in the queue, so continue until this one was taken.
        while db.scalar(select(Analysis.status).where(Analysis.id == a.id)) == "pending" and runner.work_once():
            db.rollback()
        db.rollback()
    db.refresh(a)
    return summary(a)


@router.get("/{analysis_id}/status")
def status(analysis_id: uuid.UUID, db: Db):
    a = analysis_or_404(db, analysis_id)
    return {k: getattr(a, k) for k in ("id", "status", "progress", "stage", "error")}


def candidate_out(c: Candidate) -> dict:
    return {"type": "Feature", "id": c.rank, "geometry": c.geom, "properties": {
        "label": c.label, "rank": c.rank, "area_ha": c.area_ha, "mean_score": c.mean_score, "suitability_class": c.suitability_class,
        **c.properties}}


def candidates_of(db, analysis_id) -> list[Candidate]:
    return list(db.scalars(select(Candidate).where(Candidate.analysis_id == analysis_id).order_by(Candidate.rank)))


@router.get("/{analysis_id}/results")
def results(analysis_id: uuid.UUID, db: Db):
    a = analysis_or_404(db, analysis_id, completed=True)
    return summary(a) | a.results | {"configuration": a.configuration, "candidates": {
        "type": "FeatureCollection", "features": [candidate_out(c) for c in candidates_of(db, a.id)]}}


def _image(path, ramp, vmin=0.0, vmax=1.0, band=None) -> dict:
    bands, t, crs = runner.read_bands(path)
    data = bands[band] if band else next(iter(bands.values()))
    data = data.astype("float32")
    if ramp == "classes":
        data[data == 255] = np.nan
    image, corners = render.png(data, t, crs, ramp, vmin, vmax)
    return {"image": "data:image/png;base64," + base64.b64encode(image).decode(), "coordinates": corners, "min": vmin, "max": vmax}


@router.get("/{analysis_id}/layers/{layer}")
def layer_image(analysis_id: uuid.UUID, layer: str, db: Db):
    """PNG overlay for ``classes``, ``suitability`` or one criterion's 1-5 score."""
    a = analysis_or_404(db, analysis_id, completed=True)
    out = runner.folder(a.id)
    if layer == "classes":
        return _image(out / "classes.tif", "classes")
    if layer == "suitability":
        return _image(out / "suitability.tif", "score", 1, 5)
    if layer in a.results["weights"]:
        return _image(out / "scores.tif", "score", 1, 5, band=layer)
    raise HTTPException(404, "Layer not found.")


@router.get("/{analysis_id}/inspect")
def inspect(analysis_id: uuid.UUID, db: Db, lon: float = Query(ge=-180, le=180), lat: float = Query(ge=-90, le=90)):
    return runner.inspect_point(analysis_or_404(db, analysis_id, completed=True), lon, lat)


# Sensitivity ---------------------------------------------------------------
def sensitivity_out(r: SensitivityRun) -> dict:
    return {k: getattr(r, k) for k in ("id", "analysis_id", "kind", "name", "parameters", "results", "created_at")}


@router.get("/{analysis_id}/sensitivity")
def list_sensitivity(analysis_id: uuid.UUID, db: Db):
    analysis_or_404(db, analysis_id)
    return [sensitivity_out(r) for r in db.scalars(select(SensitivityRun).where(SensitivityRun.analysis_id == analysis_id)
                                                   .order_by(SensitivityRun.created_at.desc()))]


@router.post("/{analysis_id}/sensitivity/scenario", status_code=201)
def run_scenario(analysis_id: uuid.UUID, body: ScenarioIn, db: Db, user: User):
    a = analysis_or_404(db, analysis_id, edit=True, completed=True)
    if set(body.weights) != set(a.results["weights"]):
        raise HTTPException(422, "Give one weight for each weighted criterion in the analysis.")
    run_id = uuid.uuid4()
    return _store(db, a, user, run_id, "scenario", body.name, body.model_dump(), runner.scenario(a, run_id, body.weights))


@router.post("/{analysis_id}/sensitivity/one-at-a-time", status_code=201)
def run_one_at_a_time(analysis_id: uuid.UUID, body: OneAtATimeIn, db: Db, user: User):
    a = analysis_or_404(db, analysis_id, edit=True, completed=True)
    run_id = uuid.uuid4()
    name = f"One at a time, {100 * body.change:g}% weight change"
    return _store(db, a, user, run_id, "one_at_a_time", name, body.model_dump(), runner.one_at_a_time(a, run_id, body.change))


def _store(db, a, user, run_id, kind, name, parameters, result):
    r = SensitivityRun(id=run_id, analysis_id=a.id, created_by=user.id, kind=kind, name=name, parameters=parameters, results=result)
    db.add(r)
    audit(db, "sensitivity.run", "analysis", a.id, kind=kind)
    db.commit()
    db.refresh(r)
    return sensitivity_out(r)


@router.get("/{analysis_id}/sensitivity/{run_id}/layers/{layer}")
def sensitivity_layer(analysis_id: uuid.UUID, run_id: uuid.UUID, layer: str, db: Db):
    r = db.get(SensitivityRun, run_id)
    if not r or r.analysis_id != analysis_id:
        raise HTTPException(404, "Sensitivity run not found.")
    folder = runner.folder(analysis_id) / "sensitivity" / str(run_id)
    if r.kind == "scenario" and layer == "classes":
        return _image(folder / "classes.tif", "classes")
    if r.kind == "scenario" and layer == "difference":
        d = r.results["difference"]
        bound = max(abs(d["min"]), abs(d["max"]), 0.01) if d else 1
        return _image(folder / "difference.tif", "difference", -bound, bound)
    if r.kind == "one_at_a_time" and layer == "instability":
        return _image(folder / "instability.tif", "instability", 0, max(r.results["max_instability"] or 0, 0.01))
    raise HTTPException(404, "Layer not found.")


# Exports -------------------------------------------------------------------
def _csv(rows: list[list]) -> str:
    buf = io.StringIO()
    # A leading =, +, - or @ in text would run as a formula in a spreadsheet.
    csv.writer(buf).writerows([[f"'{v}" if isinstance(v, str) and v[:1] in "=+-@" and v else v for v in r] for r in rows])
    return buf.getvalue()


@router.get("/{analysis_id}/export/{name}")
def export(analysis_id: uuid.UUID, name: str, db: Db):
    a = analysis_or_404(db, analysis_id, completed=True)
    prefix = "DEMO_" if a.uses_synthetic else ""
    if name in ("suitability.tif", "classes.tif", "scores.tif"):
        return FileResponse(storage.fetch(runner.folder(a.id) / name), media_type="image/tiff", filename=prefix + name)
    note = "Synthetic demonstration data, not research findings" if a.uses_synthetic else "Preliminary planning output, not regulatory approval"
    if name == "candidates.geojson":
        body = json.dumps({"type": "FeatureCollection", "name": a.name, "note": note, "features": [candidate_out(c) for c in candidates_of(db, a.id)]})
        media = "application/geo+json"
    elif name == "candidates.csv":
        rows = [["note", "id", "area_ha", "mean_score", "class", "latitude", "longitude"]]
        rows += [[note, c.label, round(c.area_ha, 3), round(c.mean_score, 4), c.suitability_class, *reversed(c.properties["location"])] for c in candidates_of(db, a.id)]
        body, media = _csv(rows), "text/csv"
    elif name == "statistics.csv":
        s = a.results["statistics"]
        rows = [["note", "class", "cells", "km2", "hectares", "percent"]]
        rows += [[note, c["label"], c["cells"], c["km2"], c["hectares"], c["percent"]] for c in s["classes"]]
        rows += [[note, label, *(s[k][f] for f in ("cells", "km2", "hectares", "percent"))] for label, k in (("No data", "nodata"), ("Total", "total"))]
        body, media = _csv(rows), "text/csv"
    elif name == "configuration.json":
        body, media = json.dumps({"analysis_id": str(a.id), "configuration": a.configuration, "checksums": a.results["checksums"]}, indent=1), "application/json"
    else:
        raise HTTPException(404, "Export not found.")
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{prefix}{name}"'})
