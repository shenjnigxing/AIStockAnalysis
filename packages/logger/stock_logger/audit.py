"""Audit trail writer.

The previous implementation imported the HTTP request context from the API
application, which inverted the dependency direction and made the audit
helper unusable outside the web process. The request identifier is now
supplied by the caller through a small context holder.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Protocol

_request_id: ContextVar[str] = ContextVar("stock_request_id", default="")


def set_request_id(request_id: str) -> None:
    """Bind the current request identifier for the active context."""
    _request_id.set(request_id)


def get_request_id() -> str:
    """Return the request identifier bound to the active context."""
    return _request_id.get()


def clear_request_id() -> None:
    """Unbind the request identifier (used by tests)."""
    _request_id.set("")


class AuditSink(Protocol):
    """Anything able to persist an audit entry."""

    def add_audit(self, action: str, detail: str, actor: str = "system") -> None: ...


def write_audit(sink: AuditSink, action: str, detail: str = "", actor: str = "system") -> None:
    """Record an audit entry with the active request identifier attached."""
    request_id = get_request_id()
    payload = f"request_id={request_id}; {detail}" if detail else f"request_id={request_id}"
    sink.add_audit(action=action, detail=payload, actor=actor)


class AuditWriter:
    """Adapter that lets the domain layer write audits through a repository."""

    def __init__(self, repository) -> None:
        self._repository = repository

    def add_audit(self, action: str, detail: str, actor: str = "system") -> None:
        self._repository.add(action=action, detail=detail, actor=actor)

    def write(self, action: str, detail: str = "", actor: str = "system") -> None:
        write_audit(self, action=action, detail=detail, actor=actor)
