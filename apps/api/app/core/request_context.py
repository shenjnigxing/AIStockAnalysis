"""Compatibility shim for the request identifier context.

The context holder now lives in stock_logger.audit so that the domain layer
can stamp audit entries without importing the HTTP application.
"""

from stock_logger.audit import clear_request_id, get_request_id, set_request_id

__all__ = ["clear_request_id", "get_request_id", "set_request_id"]
