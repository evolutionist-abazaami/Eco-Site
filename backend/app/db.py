"""Database sessions and ORM models. The schema lives in migrations/."""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import date, datetime
from typing import ClassVar

from sqlalchemy import BigInteger, DateTime, ForeignKey, Text, cast, create_engine, event, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.types import UserDefinedType

from .config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10, pool_recycle=240, connect_args=settings.connect_args())


@event.listens_for(Session, "after_begin")
def _set_user(session: Session, _tx, connection) -> None:
    """Tell row-level security who is acting, for this transaction only."""
    connection.execute(text("SELECT set_config('app.user_id', :id, true)"), {"id": str(session.info.get("user_id") or "")})


@contextmanager
def session_for(user_id: uuid.UUID | str | None):
    with Session(engine, expire_on_commit=False, info={"user_id": user_id}) as db:
        yield db


class GeoJSON(UserDefinedType):
    """A PostGIS geometry in EPSG:4326, read and written as a GeoJSON dict."""
    cache_ok = True

    def get_col_spec(self, **_):
        return "geometry"

    def bind_processor(self, _dialect):
        return lambda v: None if v is None else json.dumps(v)

    def bind_expression(self, value):
        return func.ST_SetSRID(func.ST_GeomFromGeoJSON(cast(value, Text)), 4326)

    def column_expression(self, col):
        return func.ST_AsGeoJSON(col, 7, type_=self)

    def result_processor(self, _dialect, _coltype):
        return lambda v: None if v is None else json.loads(v) if isinstance(v, str) else v


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {dict: JSONB, list: JSONB, datetime: DateTime(timezone=True), str: Text}


def pk():
    return mapped_column(primary_key=True, default=uuid.uuid4)


def fk(target: str, **kw):
    return mapped_column(ForeignKey(target), **kw)


def now():
    return mapped_column(server_default=func.now())


class Profile(Base):
    __tablename__ = "profiles"
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str]
    full_name: Mapped[str]
    organisation: Mapped[str] = mapped_column(default="")
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(default="analyst")
    is_active: Mapped[bool] = mapped_column(default=True)
    token_version: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = now()


class PasswordReset(Base):
    __tablename__ = "password_resets"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    profile_id: Mapped[uuid.UUID] = fk("profiles.id")
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict]


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[uuid.UUID] = pk()
    owner_id: Mapped[uuid.UUID] = fk("profiles.id")
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    country: Mapped[str] = mapped_column(default="Ghana")
    region: Mapped[str] = mapped_column(default="")
    municipality: Mapped[str] = mapped_column(default="")
    study_area: Mapped[dict | None] = mapped_column(GeoJSON)
    study_area_source: Mapped[str] = mapped_column(default="")
    is_published: Mapped[bool] = mapped_column(default=False)
    is_demo: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = now()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    workspace_id: Mapped[uuid.UUID] = fk("workspaces.id", primary_key=True)
    profile_id: Mapped[uuid.UUID] = fk("profiles.id", primary_key=True)
    can_edit: Mapped[bool] = mapped_column(default=False)


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[uuid.UUID] = pk()
    workspace_id: Mapped[uuid.UUID] = fk("workspaces.id")
    uploaded_by: Mapped[uuid.UUID | None] = fk("profiles.id")
    name: Mapped[str]
    category: Mapped[str]
    kind: Mapped[str | None]
    file_format: Mapped[str]
    original_filename: Mapped[str]
    storage_key: Mapped[str]
    processed_key: Mapped[str | None]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str]
    status: Mapped[str] = mapped_column(default="uploaded")
    crs: Mapped[str | None]
    assigned_crs: Mapped[str | None]
    extent: Mapped[dict | None] = mapped_column(GeoJSON)
    geometry_type: Mapped[str | None]
    feature_count: Mapped[int | None]
    meta: Mapped[dict] = mapped_column(default=dict)
    issues: Mapped[list] = mapped_column(default=list)
    data_source: Mapped[str] = mapped_column(default="")
    licence: Mapped[str] = mapped_column(default="")
    acquisition_date: Mapped[date | None]
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = now()


class CriterionFields:
    code: Mapped[str]
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    category: Mapped[str]
    dataset_category: Mapped[str]
    unit: Mapped[str] = mapped_column(default="")
    derivation: Mapped[str]
    attribute: Mapped[str | None]
    criterion_type: Mapped[str]
    direction: Mapped[str]
    # none_as_null: store SQL NULL rather than JSON null.
    standardisation: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    exclusion: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    justification: Mapped[str] = mapped_column(default="")
    justification_status: Mapped[str] = mapped_column(default="illustrative")
    sort_order: Mapped[int] = mapped_column(default=0)
    is_active: Mapped[bool] = mapped_column(default=True)


CRITERION_COLUMNS = [
    "code", "name", "description", "category", "dataset_category", "unit", "derivation", "attribute", "criterion_type",
    "direction", "standardisation", "exclusion", "justification", "justification_status", "sort_order", "is_active"]


class Criterion(CriterionFields, Base):
    __tablename__ = "criteria"
    id: Mapped[uuid.UUID] = pk()


class WorkspaceCriterion(CriterionFields, Base):
    __tablename__ = "workspace_criteria"
    id: Mapped[uuid.UUID] = pk()
    workspace_id: Mapped[uuid.UUID] = fk("workspaces.id")
    criterion_id: Mapped[uuid.UUID | None] = fk("criteria.id")
    dataset_id: Mapped[uuid.UUID | None] = fk("datasets.id")
    weight: Mapped[float | None]


class AHPConfiguration(Base):
    __tablename__ = "ahp_configurations"
    id: Mapped[uuid.UUID] = pk()
    workspace_id: Mapped[uuid.UUID] = fk("workspaces.id")
    created_by: Mapped[uuid.UUID | None] = fk("profiles.id")
    name: Mapped[str]
    criteria_codes: Mapped[list]
    matrix: Mapped[list]
    method: Mapped[str]
    results: Mapped[dict]
    expert_source: Mapped[str] = mapped_column(default="")
    notes: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now()


class Analysis(Base):
    __tablename__ = "analyses"
    id: Mapped[uuid.UUID] = pk()
    workspace_id: Mapped[uuid.UUID] = fk("workspaces.id")
    created_by: Mapped[uuid.UUID] = fk("profiles.id")
    name: Mapped[str]
    objective: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="draft")
    progress: Mapped[int] = mapped_column(default=0)
    stage: Mapped[str] = mapped_column(default="")
    configuration: Mapped[dict]
    results: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None]
    uses_synthetic: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = now()
    queued_at: Mapped[datetime | None]
    heartbeat_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]


class Candidate(Base):
    __tablename__ = "candidate_locations"
    id: Mapped[uuid.UUID] = pk()
    analysis_id: Mapped[uuid.UUID] = fk("analyses.id")
    label: Mapped[str]
    rank: Mapped[int]
    geom: Mapped[dict] = mapped_column(GeoJSON)
    area_ha: Mapped[float]
    mean_score: Mapped[float]
    suitability_class: Mapped[str]
    properties: Mapped[dict]


class SensitivityRun(Base):
    __tablename__ = "sensitivity_runs"
    id: Mapped[uuid.UUID] = pk()
    analysis_id: Mapped[uuid.UUID] = fk("analyses.id")
    created_by: Mapped[uuid.UUID | None] = fk("profiles.id")
    kind: Mapped[str]
    name: Mapped[str]
    parameters: Mapped[dict]
    results: Mapped[dict]
    created_at: Mapped[datetime] = now()


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[uuid.UUID] = pk()
    analysis_id: Mapped[uuid.UUID] = fk("analyses.id")
    created_by: Mapped[uuid.UUID | None] = fk("profiles.id")
    title: Mapped[str]
    storage_key: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = now()


def audit(db: Session, action: str, entity_type: str, entity_id=None, **detail) -> None:
    db.execute(text("INSERT INTO audit_logs (actor_id, action, entity_type, entity_id, detail) "
                    "VALUES (CAST(:a AS uuid), :b, :c, :d, CAST(:e AS jsonb))"),
               {"a": str(db.info["user_id"]) if db.info.get("user_id") else None, "b": action, "c": entity_type,
                "d": str(entity_id) if entity_id else None, "e": json.dumps(detail, default=str)})
