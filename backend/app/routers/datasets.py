"""Dataset upload, validation, preview and metadata."""
import base64
import json
import logging
import tempfile
import uuid
from datetime import date
from pathlib import Path
from typing import Annotated, BinaryIO

import geopandas as gpd
import numpy as np
import rasterio
from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Request, UploadFile
from fastapi import Path as PathParam
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from shapely.geometry import shape
from sqlalchemy import func, select

from ..config import settings
from ..db import Dataset, Workspace, audit, session_for
from ..schemas import DatasetCategory, DatasetUpdate, ValidateDataset
from ..security import Analyst, Db, User, workspace_or_404
from ..services import ingest, render, storage

router = APIRouter(prefix="/datasets", tags=["Datasets"])
log = logging.getLogger("ecosite.datasets")
PREVIEW_FEATURES = 4000


def dataset_out(d: Dataset) -> dict:
    return {k: getattr(d, k) for k in (
        "id", "workspace_id", "name", "category", "kind", "file_format", "original_filename", "size_bytes", "sha256", "status",
        "crs", "extent", "geometry_type", "feature_count", "meta", "issues", "data_source", "licence", "acquisition_date",
        "is_synthetic", "created_at")}


def create_dataset(db, workspace_id, user_id, stream: BinaryIO, filename: str, **fields) -> Dataset:
    suffix = Path(filename).suffix.lower()
    if suffix not in ingest.FORMATS:
        raise HTTPException(415, f"'{suffix or filename}' is not supported. Use GeoJSON, zipped shapefile, GeoPackage, GeoTIFF or CSV.")
    if settings.user_quota_mb:
        used = db.scalar(select(func.coalesce(func.sum(Dataset.size_bytes), 0)).where(Dataset.uploaded_by == user_id))
        if used > settings.user_quota_mb * 1024 ** 2:
            raise HTTPException(413, f"You have used your {settings.user_quota_mb} MB of storage. Delete datasets you no longer need.")
    dataset_id = uuid.uuid4()
    key = f"datasets/{workspace_id}/{dataset_id}/original{suffix}"
    try:
        size, digest = storage.save(key, stream, settings.max_upload_mb * 1024 ** 2)
    except storage.TooLarge as exc:
        raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB.") from exc
    d = Dataset(id=dataset_id, workspace_id=workspace_id, uploaded_by=user_id, storage_key=key, size_bytes=size, sha256=digest,
                original_filename=Path(filename).name, file_format=ingest.FORMATS[suffix], **fields)
    db.add(d)
    audit(db, "dataset.uploaded", "dataset", d.id, name=d.name)
    db.commit()
    db.refresh(d)
    return d


def process(dataset_id: uuid.UUID, user_id: uuid.UUID, assigned_crs: str | None = None, repair: bool = False,
            attribute: str | None = None) -> None:
    """Inspect a stored file and record the outcome."""
    with session_for(user_id) as db:
        d = db.get(Dataset, dataset_id)
        if d is None:
            return
        d.status = "processing"
        db.commit()
        db.refresh(d)
        area = db.scalar(select(Workspace.study_area).where(Workspace.id == d.workspace_id))
        source = storage.fetch(storage.path(d.storage_key))
        attribute = attribute or d.meta.get("required_attribute")
        try:
            r = ingest.inspect(source, d.file_format, source.with_name("processed"), shape(area) if area else None,
                               assigned_crs or d.assigned_crs, attribute, repair)
        except Exception:
            log.exception("Dataset %s could not be processed", dataset_id)
            d.status, d.issues = "invalid", [ingest.issue("error", "processing_failed", "The file could not be processed. It may be damaged.")]
            db.commit()
            return
        for k in ("status", "crs", "extent", "geometry_type", "feature_count", "kind", "issues"):
            setattr(d, k, r[k])
        d.meta = {**r["meta"], "required_attribute": attribute}
        if assigned_crs and r["crs"]:
            d.assigned_crs = assigned_crs
        d.processed_key = None
        if r["processed"] and r["status"] == "ready":
            d.processed_key = r["processed"].relative_to(settings.storage_dir.resolve()).as_posix()
            storage.publish(d.processed_key)
            d.meta = {**d.meta, "processed_sha256": storage.sha256(d.processed_key)}
        db.commit()


def dataset_or_404(db, dataset_id, edit=False) -> Dataset:
    d = db.get(Dataset, dataset_id)
    if d is None:
        raise HTTPException(404, "Dataset not found.")
    if edit:
        workspace_or_404(db, d.workspace_id, edit=True)
    return d


@router.put("/upload-parts/{upload_id}/{index}", status_code=204)
async def upload_part(upload_id: uuid.UUID, index: Annotated[int, PathParam(ge=0, le=99)], request: Request, user: Analyst):
    """Receive one piece of a large file. Send the pieces, then call upload with their count."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > storage.PART:
            raise HTTPException(413, "Each piece can be at most 4 MB.")
    try:
        await run_in_threadpool(storage.save_part, user.id, upload_id, index, bytes(data))
    except storage.TooLarge as exc:
        raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB.") from exc


@router.post("/upload", status_code=201)
def upload(workspace_id: Annotated[uuid.UUID, Form()], category: Annotated[DatasetCategory, Form()], db: Db,
           user: User, tasks: BackgroundTasks, name: Annotated[str, Form(max_length=200)] = "",
           data_source: Annotated[str, Form(max_length=2000)] = "", licence: Annotated[str, Form(max_length=500)] = "",
           acquisition_date: Annotated[date | None, Form()] = None, is_synthetic: Annotated[bool, Form()] = False,
           required_attribute: Annotated[str | None, Form()] = None, file: UploadFile | None = None,
           upload_id: Annotated[uuid.UUID | None, Form()] = None, parts: Annotated[int, Form(ge=1, le=100)] = 1,
           filename: Annotated[str, Form(max_length=255)] = ""):
    """Add a dataset from ``file``, or from pieces already sent to upload-parts."""
    workspace_or_404(db, workspace_id, edit=True)
    if (file is None) == (upload_id is None):
        raise HTTPException(422, "Send either a file or an upload_id.")
    if file is not None:
        d = _add(db, user, file.file, file.filename or "file", workspace_id, name, category, data_source, licence, acquisition_date, is_synthetic)
    else:
        with tempfile.TemporaryFile() as whole:
            try:
                storage.join_parts(user.id, upload_id, parts, whole, settings.max_upload_mb * 1024 ** 2)
                d = _add(db, user, whole, filename or "file", workspace_id, name, category, data_source, licence, acquisition_date, is_synthetic)
            except FileNotFoundError as exc:
                raise HTTPException(422, "Part of the file did not arrive. Upload it again.") from exc
            except storage.TooLarge as exc:
                raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB.") from exc
            finally:
                storage.delete_parts(user.id, upload_id)
    if settings.inline_jobs:
        process(d.id, user.id, attribute=required_attribute or None)
        db.refresh(d)
    else:
        tasks.add_task(process, d.id, user.id, attribute=required_attribute or None)
    return dataset_out(d)


def _add(db, user, stream, filename, workspace_id, name, category, data_source, licence, acquisition_date, is_synthetic) -> Dataset:
    return create_dataset(db, workspace_id, user.id, stream, filename, name=name.strip() or Path(filename).stem, category=category,
                       data_source=data_source, licence=licence, acquisition_date=acquisition_date, is_synthetic=is_synthetic)


@router.get("")
def list_datasets(db: Db, workspace_id: uuid.UUID | None = None):
    q = select(Dataset).order_by(Dataset.created_at.desc())
    if workspace_id:
        workspace_or_404(db, workspace_id)
        q = q.where(Dataset.workspace_id == workspace_id)
    return [dataset_out(d) for d in db.scalars(q.limit(500))]


@router.get("/{dataset_id}")
def get_dataset(dataset_id: uuid.UUID, db: Db):
    return dataset_out(dataset_or_404(db, dataset_id))


@router.patch("/{dataset_id}")
def update_dataset(dataset_id: uuid.UUID, body: DatasetUpdate, db: Db):
    d = dataset_or_404(db, dataset_id, edit=True)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(d, k, v)
    db.commit()
    db.refresh(d)
    return dataset_out(d)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: uuid.UUID, db: Db):
    d = dataset_or_404(db, dataset_id, edit=True)
    folder = Path(d.storage_key).parent.as_posix()
    audit(db, "dataset.deleted", "dataset", d.id, name=d.name)
    db.query(Dataset).filter(Dataset.id == d.id).delete()
    db.commit()
    storage.delete(folder)


@router.post("/{dataset_id}/validate")
def validate(dataset_id: uuid.UUID, body: ValidateDataset, db: Db, user: User):
    """Run validation again, optionally assigning a CRS or repairing geometry."""
    d = dataset_or_404(db, dataset_id, edit=True)
    if body.assigned_crs:
        try:
            ingest.parse_crs(body.assigned_crs)
        except ingest.Invalid as exc:
            raise HTTPException(422, str(exc)) from exc
    process(d.id, user.id, body.assigned_crs, body.repair, body.required_attribute)
    db.expire_all()
    return dataset_out(dataset_or_404(db, dataset_id))


@router.get("/{dataset_id}/preview")
def preview(dataset_id: uuid.UUID, db: Db):
    """Map-ready preview: simplified GeoJSON, or a coloured PNG with its corners."""
    d = dataset_or_404(db, dataset_id)
    if d.status != "ready" or not d.processed_key:
        raise HTTPException(409, "The dataset must pass validation before it can be previewed.")
    source = storage.fetch(storage.path(d.processed_key))
    if d.kind == "vector":
        frame = gpd.read_file(source, rows=PREVIEW_FEATURES).to_crs(4326)
        x0, y0, x1, y1 = frame.total_bounds
        frame.geometry = frame.geometry.simplify(max(x1 - x0, y1 - y0) / 4000)
        return {"type": "vector", "truncated": (d.feature_count or 0) > PREVIEW_FEATURES,
                "geojson": json.loads(frame.to_json(drop_id=True))}
    with rasterio.open(source) as src:
        k = max(1, int(max(src.width, src.height) / 1500))
        shape_ = (max(1, src.height // k), max(1, src.width // k))
        data = src.read(1, masked=True, out_shape=shape_).astype("float32").filled(np.nan)
        t = src.transform @ rasterio.Affine.scale(src.width / shape_[1], src.height / shape_[0])
        classes = d.meta.get("classes") if d.category == "landcover" else None
        ok = data[np.isfinite(data)]
        lo, hi = (float(v) for v in np.percentile(ok, [2, 98])) if ok.size else (0.0, 1.0)
        image, corners = render.png(data, t, src.crs, "categories" if classes else "generic", lo, hi)
    return {"type": "raster", "image": "data:image/png;base64," + base64.b64encode(image).decode(), "coordinates": corners,
            "min": lo, "max": hi, "classes": classes}


@router.get("/{dataset_id}/download")
def download(dataset_id: uuid.UUID, db: Db):
    d = dataset_or_404(db, dataset_id)
    return FileResponse(storage.fetch(storage.path(d.storage_key)), filename=d.original_filename)
