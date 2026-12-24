"""Prepare an empty hosted PostgreSQL database: ``python scripts/setup_hosted_db.py``.

Reads the owner's connection string from OWNER_DATABASE_URL and the password for the
API's restricted role from APP_PASSWORD. Safe to run again: it applies new migrations.
"""
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, make_url, text

owner = make_url(os.environ["OWNER_DATABASE_URL"]).set(drivername="postgresql+pg8000", query={})
password = os.environ["APP_PASSWORD"]
if not password.isalnum() or len(password) < 32:
    sys.exit("APP_PASSWORD must be at least 32 letters and digits.")
backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
url = owner.render_as_string(hide_password=False)
os.environ.update(ECOSITE_MIGRATION_DATABASE_URL=url, ECOSITE_DATABASE_SSL=os.environ.get("ECOSITE_DATABASE_SSL", "true"),
                  ECOSITE_DEV_WITHOUT_POSTGIS="false")

from alembic import command
from alembic.config import Config

from app.config import settings
from app.seed import seed

engine = create_engine(url, isolation_level="AUTOCOMMIT", connect_args=settings.connect_args())
with engine.connect() as c:
    exists = c.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'ecosite_app'"))
    # The password is letters and digits only, checked above: roles cannot take bound parameters.
    c.execute(text(f"{'ALTER' if exists else 'CREATE'} ROLE ecosite_app LOGIN PASSWORD '{password}'"))
    bypass = c.scalar(text("SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = 'ecosite_app'"))
    if bypass:
        sys.exit("ecosite_app would bypass row-level security. Stopping.")
config = Config(str(backend / "alembic.ini"))
command.upgrade(config, "head")
print(f"Added or updated {seed(url)} criteria.")
with engine.connect() as c:
    print("PostGIS", c.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")),
          "| policies", c.scalar(text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")))
engine.dispose()
