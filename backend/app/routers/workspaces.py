"""Workspaces, study areas, members and administrative boundaries."""
import json
import shutil
import tempfile
import uuid
from functools import lru_cache
from pathlib import Path

import geopandas as gpd
from fastapi import APIRouter, HTTPException, UploadFile
from shapely import force_2d, make_valid
from shapely.errors import GEOSException
from shapely.geometry import MultiPolygon, mapping, shape
from sqlalchemy import func, select

from ..config import BACKEND
from ..db import (
    CRITERION_COLUMNS,
    AHPConfiguration,
    Analysis,
    Criterion,
    Dataset,
    Profile,
    Workspace,
    WorkspaceCriterion,
    WorkspaceMember,
    audit,
)
from ..engine import ahp
from ..schemas import MemberIn, StudyArea, WorkspaceIn, WorkspaceUpdate
from ..security import Analyst, Db, User, workspace_or_404
from ..services import demo, ingest, storage
from .datasets import create_dataset, process

router = APIRouter(tags=["Workspaces"])


@lru_cache
def boundaries() -> dict[str, dict]:
    out = {}
    for file in sorted((BACKEND / "data/boundaries").glob("*.geojson")):
        for f in json.loads(file.read_text(encoding="utf-8"))["features"]:
            out[f["properties"]["id"]] = f
    return out


@router.get("/boundaries")
def list_boundaries(_: User):
    """Administrative areas without geometry, for pickers."""
    return sorted((f["properties"] for f in boundaries().values()), key=lambda x: (x["country"], x["region"], x["name"]))


@router.get("/boundaries/{area_id}")
def get_boundary(area_id: str, _: User):
    if area_id not in boundaries():
        raise HTTPException(404, "Administrative area not found.")
    return boundaries()[area_id]


def to_multipolygon(geom) -> dict:
    """Clean a geometry and check that it is a plausible study area."""
    geom = make_valid(force_2d(geom))
    polygons = [g for g in getattr(geom, "geoms", [geom]) if g.geom_type in ("Polygon", "MultiPolygon")]
    parts = [q for g in polygons for q in getattr(g, "geoms", [g])]
    if not parts:
        raise HTTPException(422, "The study area must be a polygon.")
    result = MultiPolygon(parts)
    x0, y0, x1, y1 = result.bounds
    if x0 < -180 or x1 > 180 or y0 < -90 or y1 > 90:
        raise HTTPException(422, "Study-area coordinates must be longitude and latitude.")
    km2 = area_km2(mapping(result))
    if km2 < 0.01 or km2 > 100_000:
        raise HTTPException(422, f"The study area is {km2:,.2f} km2. It must be between 0.01 and 100,000 km2.")
    return mapping(result)


def area_km2(geometry: dict) -> float:
    s = gpd.GeoSeries([shape(geometry)], crs=4326)
    return float(s.to_crs(s.estimate_utm_crs()).area.iloc[0] / 1e6)


def workspace_out(ws: Workspace, db, detail: bool = False) -> dict:
    out = {k: getattr(ws, k) for k in ("id", "name", "description", "country", "region", "municipality", "study_area_source",
                                       "is_published", "is_demo", "owner_id", "created_at", "updated_at")}
    out["has_study_area"] = ws.study_area is not None
    out["can_edit"] = db.scalar(select(func.can_edit_workspace(ws.id)))
    out["counts"] = {n: db.scalar(select(func.count()).select_from(m).where(m.workspace_id == ws.id))
                     for n, m in (("datasets", Dataset), ("analyses", Analysis), ("ahp_configurations", AHPConfiguration))}
    if detail:
        out["study_area"] = ws.study_area
        out["area_km2"] = area_km2(ws.study_area) if ws.study_area else None
    return out


def create(db, user, body: WorkspaceIn, **extra) -> Workspace:
    ws = Workspace(owner_id=user.id, **body.model_dump(), **extra)
    db.add(ws)
    db.flush()
    for c in db.scalars(select(Criterion)):  # inactive ones too, so that a team can switch them on
        db.add(WorkspaceCriterion(workspace_id=ws.id, criterion_id=c.id, **{k: getattr(c, k) for k in CRITERION_COLUMNS}))
    audit(db, "workspace.created", "workspace", ws.id, name=ws.name)
    return ws


@router.get("/workspaces")
def list_workspaces(db: Db, _: User):
    return [workspace_out(w, db) for w in db.scalars(select(Workspace).order_by(Workspace.updated_at.desc()))]


@router.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceIn, db: Db, user: Analyst):
    ws = create(db, user, body)
    db.commit()
    return workspace_out(ws, db, True)


@router.post("/workspaces/demo", status_code=201)
def create_demo(db: Db, user: Analyst):
    """Create a personal demonstration workspace with SYNTHETIC datasets."""
    feature = next(f for f in boundaries().values() if f["properties"]["name"] == demo.DISTRICT)
    ws = create(db, user, WorkspaceIn(
        name=demo.WORKSPACE, municipality=demo.DISTRICT, region=feature["properties"]["region"],
        description="DEMONSTRATION DATA. The district boundary is real, but every dataset is synthetic. "
                    "Replace the datasets before using any result."), is_demo=True)
    ws.study_area = to_multipolygon(shape(feature["geometry"]))
    ws.study_area_source = f"{demo.DISTRICT}, geoBoundaries (CC BY 4.0)"
    db.commit()
    criteria = list(db.scalars(select(WorkspaceCriterion).where(WorkspaceCriterion.workspace_id == ws.id)
                               .order_by(WorkspaceCriterion.sort_order)))
    with tempfile.TemporaryDirectory() as tmp:
        for layer in demo.build(shape(feature["geometry"]), Path(tmp)):
            with layer["path"].open("rb") as f:
                d = create_dataset(db, ws.id, user.id, f, layer["path"].name, name=layer["name"], category=layer["category"],
                                   data_source="Synthetic, generated by Ecosite for demonstration", is_synthetic=True)
            process(d.id, user.id, attribute=layer["attribute"])
            for c in criteria:
                if c.dataset_category == layer["category"]:
                    c.dataset_id = d.id
    weighted = [c.code for c in criteria if c.criterion_type != "constraint" and c.is_active]
    matrix = demo.comparison_matrix(weighted)
    db.add(AHPConfiguration(workspace_id=ws.id, created_by=user.id, name="Demonstration weights", criteria_codes=weighted,
                            matrix=matrix, method="eigenvector", results=ahp.calculate(matrix).to_dict(),
                            expert_source="Illustrative judgments supplied with the demonstration. No experts were consulted."))
    db.commit()
    return workspace_out(ws, db, True)


@router.get("/workspaces/{workspace_id}")
def get_workspace(workspace_id: uuid.UUID, db: Db):
    return workspace_out(workspace_or_404(db, workspace_id), db, True)


@router.patch("/workspaces/{workspace_id}")
def update_workspace(workspace_id: uuid.UUID, body: WorkspaceUpdate, db: Db):
    ws = workspace_or_404(db, workspace_id, edit=True)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(ws, k, v)
    audit(db, "workspace.updated", "workspace", ws.id, **changes)
    db.commit()
    db.refresh(ws)
    return workspace_out(ws, db, True)


@router.delete("/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: uuid.UUID, db: Db):
    ws = workspace_or_404(db, workspace_id, edit=True)
    if not db.scalar(select(func.owns_workspace(ws.id))):
        raise HTTPException(403, "Only the owner can delete a workspace.")
    analyses = list(db.scalars(select(Analysis.id).where(Analysis.workspace_id == ws.id)))
    audit(db, "workspace.deleted", "workspace", ws.id, name=ws.name)
    db.query(Workspace).filter(Workspace.id == ws.id).delete()
    db.commit()
    storage.delete(f"datasets/{workspace_id}")
    for a in analyses:
        storage.delete(f"analyses/{a}")


@router.put("/workspaces/{workspace_id}/study-area")
def set_study_area(workspace_id: uuid.UUID, body: StudyArea, db: Db):
    ws = workspace_or_404(db, workspace_id, edit=True)
    if body.admin_area_id:
        feature = boundaries().get(body.admin_area_id)
        if not feature:
            raise HTTPException(404, "Administrative area not found.")
        props, geometry = feature["properties"], feature["geometry"]
        ws.municipality, ws.region, ws.country = props["name"], props["region"], props["country"]
        source = f"{props['name']}, geoBoundaries (CC BY 4.0)"
    else:
        geometry, source = body.geometry, "Drawn on the map"
    try:
        ws.study_area = to_multipolygon(shape(geometry))
    except (GEOSException, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        raise HTTPException(422, "The geometry is not valid GeoJSON.") from exc
    return _saved(db, ws, source)


@router.post("/workspaces/{workspace_id}/study-area/upload")
def upload_study_area(workspace_id: uuid.UUID, file: UploadFile, db: Db):
    ws = workspace_or_404(db, workspace_id, edit=True)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".geojson", ".json", ".zip", ".gpkg"):
        raise HTTPException(415, "Upload a GeoJSON, GeoPackage or zipped shapefile.")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"boundary{suffix}"
        with path.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        try:
            ws.study_area = to_multipolygon(ingest.read_boundary(path, ingest.FORMATS[suffix]))
        except ingest.Invalid as exc:
            raise HTTPException(422, str(exc)) from exc
    return _saved(db, ws, f"Uploaded file: {file.filename}")


def _saved(db, ws, source):
    ws.study_area_source = source
    audit(db, "workspace.study_area", "workspace", ws.id, source=source)
    db.commit()
    db.refresh(ws)
    return workspace_out(ws, db, True)


@router.get("/workspaces/{workspace_id}/members")
def list_members(workspace_id: uuid.UUID, db: Db):
    workspace_or_404(db, workspace_id, edit=True)
    rows = db.execute(select(WorkspaceMember, Profile).join(Profile, Profile.id == WorkspaceMember.profile_id)
                      .where(WorkspaceMember.workspace_id == workspace_id))
    return [{"profile_id": p.id, "email": p.email, "full_name": p.full_name, "can_edit": m.can_edit} for m, p in rows]


@router.post("/workspaces/{workspace_id}/members", status_code=201)
def add_member(workspace_id: uuid.UUID, body: MemberIn, db: Db, user: User):
    workspace_or_404(db, workspace_id, edit=True)
    if not db.scalar(select(func.owns_workspace(workspace_id))):
        raise HTTPException(403, "Only the owner can share a workspace.")
    person = db.scalar(select(Profile).where(Profile.email == body.email.lower()))
    if not person:
        raise HTTPException(404, "No Ecosite account uses this email address.")
    if person.id == user.id:
        raise HTTPException(422, "You already have access to this workspace.")
    db.merge(WorkspaceMember(workspace_id=workspace_id, profile_id=person.id, can_edit=body.can_edit))
    audit(db, "workspace.shared", "workspace", workspace_id, member=person.id, can_edit=body.can_edit)
    db.commit()
    return {"profile_id": person.id, "email": person.email, "full_name": person.full_name, "can_edit": body.can_edit}


@router.delete("/workspaces/{workspace_id}/members/{profile_id}", status_code=204)
def remove_member(workspace_id: uuid.UUID, profile_id: uuid.UUID, db: Db):
    workspace_or_404(db, workspace_id, edit=True)
    if not db.scalar(select(func.owns_workspace(workspace_id))):
        raise HTTPException(403, "Only the owner can manage access.")
    db.query(WorkspaceMember).filter_by(workspace_id=workspace_id, profile_id=profile_id).delete()
    db.commit()
