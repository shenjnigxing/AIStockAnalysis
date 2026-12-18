"""Persistence layer: ORM models, sessions, migrations and repositories.

stock_db sits below the domain services and below the HTTP layer, so both can
depend on it without creating a cycle.
"""

from stock_db.base import Base
from stock_db.session import SessionLocal, engine, get_session, session_scope

__all__ = ["Base", "SessionLocal", "engine", "get_session", "session_scope"]
