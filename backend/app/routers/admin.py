"""Administration: users, audit log and application settings."""
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import StringConstraints
from sqlalchemy import func, select, text

from ..db import Analysis, AppSetting, Dataset, Profile, Workspace, audit
from ..schemas import Body, UserUpdate
from ..security import Admin, Db, User
from .auth import profile_out

router = APIRouter(tags=["Administration"])


class AppSettings(Body):
    notice: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


@router.get("/settings")
def get_settings(db: Db, _: User):
    row = db.get(AppSetting, "general")
    return row.value if row else AppSettings().model_dump()


@router.put("/admin/settings")
def put_settings(body: AppSettings, db: Db, _: Admin):
    db.merge(AppSetting(key="general", value=body.model_dump()))
    audit(db, "settings.updated", "settings", "general")
    db.commit()
    return body


@router.get("/admin/overview")
def overview(db: Db, _: Admin):
    return {n: db.scalar(select(func.count()).select_from(m)) for n, m in
            (("users", Profile), ("workspaces", Workspace), ("datasets", Dataset), ("analyses", Analysis))}


@router.get("/admin/users")
def users(db: Db, _: Admin):
    return [profile_out(u) for u in db.scalars(select(Profile).order_by(Profile.created_at))]


@router.patch("/admin/users/{user_id}")
def update_user(user_id: uuid.UUID, body: UserUpdate, db: Db, admin: Admin):
    if user_id == admin.id:
        raise HTTPException(422, "You cannot change your own role or status.")
    u = db.get(Profile, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(u, k, v)
    audit(db, "user.updated", "profile", u.id, **changes)
    db.commit()
    return profile_out(u)


@router.get("/admin/audit")
def audit_log(db: Db, _: Admin):
    rows = db.execute(text("SELECT l.id, l.action, l.entity_type, l.entity_id, l.detail, l.created_at, p.email AS actor "
                           "FROM audit_logs l LEFT JOIN profiles p ON p.id = l.actor_id ORDER BY l.id DESC LIMIT 200"))
    return [dict(r._mapping) for r in rows]
