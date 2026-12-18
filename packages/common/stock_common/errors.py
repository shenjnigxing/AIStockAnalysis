"""Domain errors shared by every layer.

Service code raises these; the HTTP layer maps them onto status codes. That
keeps the API surface honest without leaking transport concerns into the
domain services.
"""

from __future__ import annotations


class DomainError(Exception):
    """Base class for expected, user-facing failures."""

    code: str = "domain_error"
    http_status: int = 400

    def __init__(self, message: str, *, detail: object | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def to_payload(self) -> dict:
        payload: dict[str, object] = {"code": self.code, "message": self.message}
        if self.detail is not None:
            payload["detail"] = self.detail
        return payload


class ValidationError(DomainError):
    code = "validation_error"
    http_status = 422


class NotFoundError(DomainError):
    code = "not_found"
    http_status = 404


class ConflictError(DomainError):
    code = "conflict"
    http_status = 409


class UnauthorizedError(DomainError):
    code = "unauthorized"
    http_status = 401


class RiskRejectedError(DomainError):
    code = "risk_rejected"
    http_status = 409


class ProviderError(DomainError):
    """An external data provider failed or returned unusable data."""

    code = "provider_error"
    http_status = 502


class TradingSessionError(DomainError):
    """An order was attempted outside a tradable session."""

    code = "outside_trading_session"
    http_status = 409
