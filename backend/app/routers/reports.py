"""PDF reports."""
import re
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select

from ..db import Analysis, Report, SensitivityRun, audit
from ..schemas import ReportIn
from ..security import Db, User, analysis_or_404, workspace_or_404
from ..services import report, storage
from .analysis import candidates_of

router = APIRouter(prefix="/reports", tags=["Reports"])


def report_out(r: Report, a: Analysis) -> dict:
    return {"id": r.id, "analysis_id": r.analysis_id, "analysis_name": a.name, "workspace_id": a.workspace_id, "title": r.title,
            "size_bytes": r.size_bytes, "uses_synthetic": a.uses_synthetic, "created_at": r.created_at}


@router.post("/generate", status_code=201)
def generate(body: ReportIn, db: Db, user: User):
    a = analysis_or_404(db, body.analysis_id, edit=True, completed=True)
    ws = workspace_or_404(db, a.workspace_id)
    runs = list(db.scalars(select(SensitivityRun).where(SensitivityRun.analysis_id == a.id).order_by(SensitivityRun.created_at)))
    report_id = uuid.uuid4()
    key = f"analyses/{a.id}/reports/{report_id}.pdf"
    report.build(a, ws, candidates_of(db, a.id), runs, body.title, storage.path(key))
    storage.publish(key)
    r = Report(id=report_id, analysis_id=a.id, created_by=user.id, title=body.title, storage_key=key, size_bytes=storage.path(key).stat().st_size)
    db.add(r)
    audit(db, "report.generated", "report", r.id, title=r.title)
    db.commit()
    db.refresh(r)
    return report_out(r, a)


@router.get("")
def list_reports(db: Db, workspace_id: uuid.UUID | None = None):
    q = select(Report, Analysis).join(Analysis, Analysis.id == Report.analysis_id).order_by(Report.created_at.desc())
    if workspace_id:
        q = q.where(Analysis.workspace_id == workspace_id)
    return [report_out(r, a) for r, a in db.execute(q.limit(200))]


def _get(db, report_id) -> Report:
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found.")
    return r


@router.get("/{report_id}")
def download(report_id: uuid.UUID, db: Db):
    r = _get(db, report_id)
    name = re.sub(r"[^\w-]+", "-", r.title).strip("-") or "report"
    return FileResponse(storage.fetch(storage.path(r.storage_key)), media_type="application/pdf", filename=f"{name}.pdf")


@router.delete("/{report_id}", status_code=204)
def delete(report_id: uuid.UUID, db: Db):
    r = _get(db, report_id)
    analysis_or_404(db, r.analysis_id, edit=True)
    key = r.storage_key
    db.delete(r)
    db.commit()
    storage.delete(key)
