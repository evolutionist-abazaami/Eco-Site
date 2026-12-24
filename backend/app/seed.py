"""Load the starting criteria: ``python -m app.seed``. Existing rows are kept."""
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert

from .config import settings
from .db import Criterion
from .services.defaults import CRITERIA


def seed(url: str) -> int:
    engine = create_engine(url, connect_args=settings.connect_args())
    with engine.begin() as connection:
        added = connection.execute(insert(Criterion).values(CRITERIA).on_conflict_do_nothing(index_elements=["code"])).rowcount
    engine.dispose()
    return added


if __name__ == "__main__":
    print(f"Added {seed(settings.migration_database_url)} criteria.")
