"""FastAPI dependencies: session, unit of work and authentication."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from stock_common.errors import UnauthorizedError
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_db.session import get_session_factory


def get_db() -> Generator[Session, None, None]:
    """Yield a request-scoped database session."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_uow(db: Session = Depends(get_db)) -> Generator[UnitOfWork, None, None]:
    """Yield a unit of work that exposes every repository."""
    yield UnitOfWork.for_session(db)


def require_api_token(
    authorization: str | None = Header(default=None),
    x_api_token: str | None = Header(default=None),
) -> None:
    """Enforce the API token when one is configured.

    An empty API_TOKEN means the service runs open, which is only acceptable
    for a local single-user installation on a trusted machine.
    """
    expected = settings.api_token
    if not expected:
        return
    supplied = ""
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    elif x_api_token:
        supplied = x_api_token.strip()
    if supplied != expected:
        raise UnauthorizedError("缺少或无效的 API 访问令牌。")
