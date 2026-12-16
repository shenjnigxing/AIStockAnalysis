from sqlalchemy import inspect, text

from app.db.base import Base
from app.db.session import engine


def init_db() -> None:
    # Import models before metadata create_all.
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # Add market-data provenance to existing databases without dropping history.
    with engine.begin() as connection:
        inspector = inspect(connection)
        for table_name in ("daily_bars", "minute_bars", "realtime_quotes", "screener_runs"):
            columns = {column["name"] for column in inspector.get_columns(table_name)}
            if "source_provider" not in columns:
                connection.execute(
                    text(
                        f"ALTER TABLE {table_name} "
                        "ADD COLUMN source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'"
                    )
                )
