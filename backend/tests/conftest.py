"""Each test process gets its own database and storage folder."""
import os
import tempfile
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, make_url, text

BACKEND = Path(__file__).resolve().parents[1]
DB_NAME = f"ecosite_test_{uuid.uuid4().hex[:10]}"
TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)

from app.config import Settings

_base = Settings()
ADMIN_URL = make_url(_base.migration_database_url)
OWNER = ADMIN_URL.set(database=DB_NAME).render_as_string(hide_password=False)
os.environ.update(
    ECOSITE_DATABASE_URL=make_url(_base.database_url).set(database=DB_NAME).render_as_string(hide_password=False),
    ECOSITE_MIGRATION_DATABASE_URL=OWNER, ECOSITE_STORAGE_DIR=TMP.name, ECOSITE_EMBEDDED_WORKER="false",
    ECOSITE_SECRET_KEY="test-secret-that-is-long-enough-for-hs256")


@pytest.fixture(scope="session")
def client():
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient

    server = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with server.connect() as c:
        c.execute(text(f'CREATE DATABASE "{DB_NAME}"'))
    import app.config
    app.config.settings = app.config.Settings()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.attributes["url"] = OWNER
    command.upgrade(cfg, "head")
    from app.db import engine
    from app.main import app as api
    from app.routers.auth import limit
    from app.seed import seed
    seed(OWNER)
    limit.dependency.limit = 10_000
    with TestClient(api) as test_client:
        yield test_client
    engine.dispose()
    with server.connect() as c:
        c.execute(text(f'DROP DATABASE "{DB_NAME}" WITH (FORCE)'))
    server.dispose()


class Account:
    def __init__(self, client, email):
        self.client, self.email = client, email
        r = client.post("/auth/register", json={"email": email, "password": "correct horse battery", "full_name": email.split("@")[0]})
        assert r.status_code == 201, r.text
        self.id = r.json()["user"]["id"]
        self.role = r.json()["user"]["role"]
        self.headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def __getattr__(self, method):
        def call(url, expect=None, **kw):
            r = getattr(self.client, method)(url, headers=self.headers, **kw)
            if expect:
                assert r.status_code == expect, f"{r.status_code}: {r.text[:600]}"
                return r.json() if r.content and "json" in r.headers.get("content-type", "") else r
            return r
        return call


@pytest.fixture(scope="session")
def account(client):
    return lambda email=None: Account(client, email or f"{uuid.uuid4().hex[:8]}@example.com")
