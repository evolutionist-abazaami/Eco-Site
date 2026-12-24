"""Tables for hosting without a permanent disk, and for a shared sign-in limit."""
from alembic import op

revision = "0002"
down_revision = "0001"

# Neither table has row policies: keys and digests are made by the server, and every
# route checks access to the dataset, analysis or report before it reads a file.
STATEMENTS = [
    """CREATE TABLE stored_files (
         key text NOT NULL, part int NOT NULL, version uuid NOT NULL, data bytea NOT NULL,
         created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (key, part))""",
    "ALTER TABLE stored_files ALTER COLUMN data SET STORAGE EXTERNAL",
    "CREATE TABLE attempts (client text NOT NULL, at timestamptz NOT NULL DEFAULT now())",
    "CREATE INDEX ON attempts (client, at)",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON stored_files, attempts TO ecosite_app",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.get_bind().exec_driver_sql(statement)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("DROP TABLE stored_files, attempts")
