"""Global criteria (administrators) and per-workspace criteria (analysts)."""
import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..db import CRITERION_COLUMNS, Criterion, Dataset, WorkspaceCriterion, audit
from ..schemas import CriterionIn, WorkspaceCriterionIn
from ..security import Admin, Db, User, workspace_or_404

router = APIRouter(tags=["Criteria"])


def criterion_out(c) -> dict:
    out = {"id": c.id, **{k: getattr(c, k) for k in CRITERION_COLUMNS}}
    if isinstance(c, WorkspaceCriterion):
        out |= {"workspace_id": c.workspace_id, "dataset_id": c.dataset_id, "weight": c.weight}
    return out


def _commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "A criterion with this code already exists.") from exc


@router.get("/criteria")
def list_criteria(db: Db, _: User):
    return [criterion_out(c) for c in db.scalars(select(Criterion).order_by(Criterion.sort_order, Criterion.name))]


@router.post("/criteria", status_code=201)
def create_criterion(body: CriterionIn, db: Db, _: Admin):
    c = Criterion(**body.model_dump(), sort_order=100)
    db.add(c)
    audit(db, "criterion.created", "criterion", body.code)
    _commit(db)
    return criterion_out(c)


@router.put("/criteria/{criterion_id}")
def update_criterion(criterion_id: uuid.UUID, body: CriterionIn, db: Db, _: Admin):
    c = db.get(Criterion, criterion_id)
    if not c:
        raise HTTPException(404, "Criterion not found.")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    audit(db, "criterion.updated", "criterion", c.code)
    _commit(db)
    return criterion_out(c)


def _check_dataset(db, workspace_id, dataset_id):
    if dataset_id:
        d = db.get(Dataset, dataset_id)
        if not d or d.workspace_id != workspace_id:
            raise HTTPException(422, "The dataset does not belong to this workspace.")


@router.get("/workspaces/{workspace_id}/criteria")
def list_workspace_criteria(workspace_id: uuid.UUID, db: Db):
    workspace_or_404(db, workspace_id)
    return [criterion_out(c) for c in db.scalars(select(WorkspaceCriterion).where(WorkspaceCriterion.workspace_id == workspace_id)
                                                 .order_by(WorkspaceCriterion.sort_order, WorkspaceCriterion.name))]


@router.post("/workspaces/{workspace_id}/criteria", status_code=201)
def add_workspace_criterion(workspace_id: uuid.UUID, body: CriterionIn, db: Db):
    workspace_or_404(db, workspace_id, edit=True)
    c = WorkspaceCriterion(workspace_id=workspace_id, sort_order=100, **body.model_dump())
    db.add(c)
    _commit(db)
    return criterion_out(c)


@router.put("/workspaces/{workspace_id}/criteria/{criterion_id}")
def update_workspace_criterion(workspace_id: uuid.UUID, criterion_id: uuid.UUID, body: WorkspaceCriterionIn, db: Db):
    workspace_or_404(db, workspace_id, edit=True)
    c = db.get(WorkspaceCriterion, criterion_id)
    if not c or c.workspace_id != workspace_id:
        raise HTTPException(404, "Criterion not found.")
    _check_dataset(db, workspace_id, body.dataset_id)
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    audit(db, "criterion.updated", "workspace_criterion", c.id, code=c.code)
    db.commit()
    return criterion_out(c)


@router.delete("/workspaces/{workspace_id}/criteria/{criterion_id}", status_code=204)
def delete_workspace_criterion(workspace_id: uuid.UUID, criterion_id: uuid.UUID, db: Db):
    workspace_or_404(db, workspace_id, edit=True)
    db.query(WorkspaceCriterion).filter_by(workspace_id=workspace_id, id=criterion_id).delete()
    db.commit()
