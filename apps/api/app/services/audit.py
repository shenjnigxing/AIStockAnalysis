"""Deprecated shim: use stock_logger.audit directly."""

from stock_logger.audit import (
    AuditWriter,
    clear_request_id,
    get_request_id,
    set_request_id,
    write_audit,
)

__all__ = [
    "AuditWriter",
    "clear_request_id",
    "get_request_id",
    "set_request_id",
    "write_audit",
]
