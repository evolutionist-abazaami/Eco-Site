"""AHP calculation and saved weighting configurations."""
import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..db import AHPConfiguration, WorkspaceCriterion, audit
from ..engine import ahp
from ..schemas import AHPConfigIn, Matrix
from ..security import Db, User, workspace_or_404

router = APIRouter(prefix="/ahp", tags=["AHP"])


@router.post("/calculate")
def calculate(body: Matrix, _: User):
    return ahp.calculate(body.matrix, body.method).to_dict()


@router.post("/consistency")
def consistency(body: Matrix, _: User):
    r = ahp.calculate(body.matrix, body.method)
    return {k: getattr(r, k) for k in ("n", "lambda_max", "consistency_index", "random_index", "consistency_ratio", "is_consistent")}


@router.get("/random-index")
def random_index():
    return {"source": "Saaty (1980), The Analytic Hierarchy Process", "values": ahp.RANDOM_INDEX, "threshold": ahp.CR_THRESHOLD}


def config_out(c: AHPConfiguration) -> dict:
    return {k: getattr(c, k) for k in ("id", "workspace_id", "name", "criteria_codes", "matrix", "method", "results", "expert_source",
                                       "notes", "created_at")}


@router.get("/configurations")
def list_configurations(workspace_id: uuid.UUID, db: Db):
    workspace_or_404(db, workspace_id)
    return [config_out(c) for c in db.scalars(select(AHPConfiguration).where(AHPConfiguration.workspace_id == workspace_id)
                                              .order_by(AHPConfiguration.created_at.desc()))]


@router.post("/configurations", status_code=201)
def save_configuration(body: AHPConfigIn, db: Db, user: User):
    """Save a matrix. Weights and CR are always recalculated on the server."""
    workspace_or_404(db, body.workspace_id, edit=True)
    codes = body.criteria_codes
    if len(set(codes)) != len(codes) or len(codes) != len(body.matrix):
        raise HTTPException(422, "Give each criterion once, in the same order as the matrix rows.")
    rows = {c.code: c for c in db.scalars(select(WorkspaceCriterion).where(WorkspaceCriterion.workspace_id == body.workspace_id))}
    bad = [c for c in codes if c not in rows or rows[c].criterion_type == "constraint"]
    if bad:
        raise HTTPException(422, f"These are not weighted criteria in this workspace: {', '.join(bad)}.")
    result = ahp.calculate(body.matrix, body.method)
    c = AHPConfiguration(workspace_id=body.workspace_id, created_by=user.id, name=body.name, criteria_codes=codes, matrix=result.matrix,
                         method=body.method, results=result.to_dict(), expert_source=body.expert_source, notes=body.notes)
    db.add(c)
    for code, row in rows.items():
        row.weight = result.weights[codes.index(code)] if code in codes else None
    audit(db, "ahp.saved", "ahp_configuration", None, name=c.name, consistency_ratio=result.consistency_ratio)
    db.commit()
    db.refresh(c)
    return config_out(c)


@router.delete("/configurations/{config_id}", status_code=204)
def delete_configuration(config_id: uuid.UUID, db: Db):
    c = db.get(AHPConfiguration, config_id)
    if not c:
        raise HTTPException(404, "Configuration not found.")
    workspace_or_404(db, c.workspace_id, edit=True)
    db.delete(c)
    db.commit()
