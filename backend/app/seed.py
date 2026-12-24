"""Load the starting criteria: ``python -m app.seed``.

Rows that still carry the placeholder note are brought up to date. Rows with their own justification are kept.
"""
from sqlalchemy import create_engine, or_
from sqlalchemy.dialects.postgresql import insert

from .config import settings
from .db import Criterion
from .services.defaults import CRITERIA, NOTE


def seed(url: str) -> int:
    engine = create_engine(url, connect_args=settings.connect_args())
    with engine.begin() as connection:
        rows = insert(Criterion).values(CRITERIA)
        new = {k: rows.excluded[k] for k in CRITERIA[0] if k != "code"}
        changed = or_(*(getattr(Criterion, k).is_distinct_from(v) for k, v in new.items()))
        count = connection.execute(rows.on_conflict_do_update(index_elements=["code"], set_=new,
                                                              where=(Criterion.justification == NOTE) & changed)).rowcount
    engine.dispose()
    return count


if __name__ == "__main__":
    print(f"Added or updated {seed(settings.migration_database_url)} criteria.")
