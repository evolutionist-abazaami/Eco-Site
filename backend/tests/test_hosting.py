"""Running without a permanent disk: files live in the database, jobs finish inside the request."""
import json
import shutil
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import text


@pytest.fixture
def hosted(client, monkeypatch):
    from app.services import storage
    for name, value in (("storage", "database"), ("inline_jobs", True)):
        monkeypatch.setattr(storage.settings, name, value)
    return storage


def forget(storage):
    """What another machine would see: no local files."""
    shutil.rmtree(storage.settings.storage_dir, ignore_errors=True)
    storage._versions.clear()


def rows(key):
    from app.db import session_for
    with session_for(None) as db:
        return db.scalar(text("SELECT count(*) FROM stored_files WHERE starts_with(key, :k)"), {"k": key})


def test_files_survive_and_replacements_are_seen(hosted):
    key = f"datasets/{uuid.uuid4()}/a.bin"
    first = bytes(range(256)) * 20_000  # 5 MB, so it needs two parts
    target = hosted.path(key)
    target.parent.mkdir(parents=True)
    target.write_bytes(first)
    hosted.publish(key)
    assert rows(key) == 2
    forget(hosted)
    assert hosted.fetch(target).read_bytes() == first
    # Another machine replaces the file: the stale local copy must not be used.
    stale = hosted._versions[key]
    target.write_bytes(b"new")
    hosted.publish(key)
    target.write_bytes(first)
    hosted._versions[key] = stale
    assert hosted.fetch(target).read_bytes() == b"new"
    hosted.delete(key)
    assert rows(key) == 0 and not target.exists()


def test_whole_workflow_without_a_disk(hosted, account):
    user = account()
    ws = user.post("/workspaces/demo", 201)
    forget(hosted)
    config = user.get(f"/ahp/configurations?workspace_id={ws['id']}", 200)[0]
    a = user.post("/analysis", 201, json={"workspace_id": ws["id"], "name": "Hosted", "ahp_configuration_id": config["id"],
                                         "constraint_codes": ["protected"], "processing": {"resolution_m": 150}})
    assert user.post(f"/analysis/{a['id']}/run", 202)["status"] == "completed"
    url = f"/analysis/{a['id']}"
    result = user.get(f"{url}/results", 200)
    lon, lat = result["candidates"]["features"][0]["properties"]["location"] if result["candidates"]["features"] else (-1.4, 6.6)
    for check in (lambda: user.get(f"{url}/layers/classes", 200), lambda: user.get(f"{url}/inspect?lon={lon}&lat={lat}", 200),
                  lambda: user.get(f"{url}/export/scores.tif", 200),
                  lambda: user.post(f"{url}/sensitivity/one-at-a-time", 201, json={"change": 0.2})):
        forget(hosted)
        assert check()
    run = user.get(f"{url}/sensitivity", 200)[0]["id"]
    report = user.post("/reports/generate", 201, json={"analysis_id": a["id"], "title": "Hosted"})
    forget(hosted)
    user.get(f"{url}/sensitivity/{run}/layers/instability", 200)
    assert user.get(f"/reports/{report['id']}", 200).content.startswith(b"%PDF")
    user.delete(f"/workspaces/{ws['id']}", 204)
    assert rows(f"analyses/{a['id']}") == rows(f"datasets/{ws['id']}") == 0


def test_upload_in_pieces(hosted, account):
    user, other = account(), account()
    ws = user.post("/workspaces", 201, json={"name": "Pieces"})
    points = [{"type": "Feature", "properties": {"note": "x" * 900}, "geometry": {"type": "Point", "coordinates": [-1.5 + k / 1e5, 6.6]}} for k in range(5000)]
    data = json.dumps({"type": "FeatureCollection", "features": points}).encode()
    size, upload = 4 * 1024 ** 2, str(uuid.uuid4())
    pieces = [data[k:k + size] for k in range(0, len(data), size)]
    assert len(pieces) == 2
    form = {"workspace_id": ws["id"], "category": "other", "upload_id": upload, "parts": 2, "filename": "points.geojson"}
    user.put(f"/datasets/upload-parts/{upload}/0", 204, content=pieces[0])
    assert user.post("/datasets/upload", data=form).status_code == 422  # the second piece is missing
    for k, piece in enumerate(pieces):
        user.put(f"/datasets/upload-parts/{upload}/{k}", 204, content=piece)
    theirs = other.post("/workspaces", 201, json={"name": "Theirs"})
    assert other.post("/datasets/upload", data=form | {"workspace_id": theirs["id"]}).status_code == 422  # pieces belong to one person
    d = user.post("/datasets/upload", 201, data=form)
    assert (d["status"], d["feature_count"], d["size_bytes"]) == ("ready", 5000, len(data))
    assert rows(f"uploads/{user.id}") == 0
    assert user.put(f"/datasets/upload-parts/{upload}/0", content=b"x" * (size + 1)).status_code == 413


def test_quota(hosted, account, monkeypatch):
    monkeypatch.setattr(hosted.settings, "user_quota_mb", 1)
    user = account()
    ws = user.post("/workspaces", 201, json={"name": "Quota"})
    csv = b"name,latitude,longitude\n" + b"a,6.6,-1.5\n" * 100_000
    send = lambda: user.post("/datasets/upload", files={"file": ("a.csv", csv)}, data={"workspace_id": ws["id"], "category": "other"})
    assert send().status_code == 201
    assert send().status_code == 413


def test_sign_in_limit_is_per_address(client):
    from types import SimpleNamespace

    from app.security import RateLimit
    limit = RateLimit(3, 300)
    a, b = (SimpleNamespace(client=SimpleNamespace(host=h)) for h in ("203.0.113.1", "203.0.113.2"))
    for _ in range(3):
        limit(a)
    with pytest.raises(HTTPException) as error:
        limit(a)
    assert error.value.status_code == 429
    limit(b)


def test_root_path(client):
    """The API answers when the host keeps the /api prefix."""
    from app.main import app
    before = app.root_path
    app.root_path = "/api"
    try:
        assert client.get("/api/health").json() == {"status": "ok"}
    finally:
        app.root_path = before
