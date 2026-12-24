from alembic import context
from sqlalchemy import create_engine

from app.config import settings

url = context.config.attributes.get("url") or settings.migration_database_url
with create_engine(url, connect_args=settings.connect_args()).connect() as connection:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()
