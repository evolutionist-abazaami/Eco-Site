"""Initial schema with row-level security."""
import re
from pathlib import Path

from alembic import op

from app.config import settings

revision = "0001"
down_revision = None


def statements(sql: str) -> list[str]:
    """Split on semicolons outside $$ bodies and comments (one statement per call)."""
    parts, current = [], ""
    for token in re.findall(r"\$\$.*?\$\$|--[^\n]*|;|[^;$-]+|.", sql, re.DOTALL):
        if token == ";":
            parts.append(current)
            current = ""
        elif not token.startswith("--"):
            current += token
    return [p for p in parts if p.strip()]


# Development stand-in for machines where the PostGIS library cannot be loaded.
# It stores GeoJSON and offers only the functions the API calls: no spatial SQL.
SHIM = """
CREATE FUNCTION ST_GeomFromGeoJSON(g text) RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$ SELECT g::jsonb $$;
CREATE FUNCTION ST_SetSRID(g jsonb, srid int) RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$ SELECT g $$;
CREATE FUNCTION ST_AsGeoJSON(g jsonb, digits int) RETURNS text LANGUAGE sql IMMUTABLE AS $$ SELECT g::text $$;
"""


def without_postgis(sql: str) -> str:
    sql = sql.replace("CREATE EXTENSION IF NOT EXISTS postgis;", SHIM)
    sql = re.sub(r"geometry\(\w+,4326\)", "jsonb", sql)
    sql = re.sub(r"CREATE INDEX ON \w+ USING gist [^;]+;", "", sql)
    return re.sub(r"REVOKE [^;]+ON spatial_ref_sys[^;]+;", "", sql)


def upgrade() -> None:
    sql = (Path(__file__).parent / "0001_initial.sql").read_text(encoding="utf-8")
    if settings.dev_without_postgis:
        sql = without_postgis(sql)
    for statement in statements(sql):
        op.get_bind().exec_driver_sql(statement)


def downgrade() -> None:
    raise NotImplementedError("Restore from a backup instead of dropping the initial schema.")
