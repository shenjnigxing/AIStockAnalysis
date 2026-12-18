"""Compatibility re-export of the schema bootstrap."""

from stock_db.migrations import current_version, init_db, pending_versions, run_migrations

__all__ = ["current_version", "init_db", "pending_versions", "run_migrations"]
