"""Engine and session management.

The engine is created lazily and points at a repository-relative default
database file, so a fresh checkout works on any machine without editing
configuration.
"""

from __future__ import annotations

import os
from collections.abc import Generator, Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from stock_config.settings import settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _engine_kwargs() -> dict:
    url = settings.database_url
    kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url.startswith("sqlite:///:memory:"):
            # One shared connection keeps the schema visible to every session.
            kwargs["poolclass"] = StaticPool
        else:
            raw = url.split("sqlite:///")[-1]
            directory = os.path.dirname(raw)
            if directory:
                os.makedirs(directory, exist_ok=True)
    return kwargs


def get_engine() -> Engine:
    """Return the process-wide engine, creating it on first use."""
    global _engine
    if _engine is None:
        _engine = create_engine(settings.database_url, **_engine_kwargs())
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the process-wide session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(), autoflush=False, autocommit=False, future=True
        )
    return _session_factory


#: Convenience aliases kept for call-site readability.
def engine_factory() -> Engine:  # pragma: no cover - alias
    return get_engine()


engine = get_engine()
SessionLocal = get_session_factory()


def reset_engine() -> None:
    """Dispose the engine and factory (used when the database URL changes)."""
    global _engine, _session_factory, engine, SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
    engine = get_engine()
    SessionLocal = get_session_factory()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Provide a transactional scope around a series of operations."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a request-scoped session."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
