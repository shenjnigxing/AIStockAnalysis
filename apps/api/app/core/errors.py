"""Uniform error handling.

Every failure leaves the API in the same shape so that the frontend never has
to guess:

    {"error": {"code": "...", "message": "...", "detail": ...}, "request_id": "..."}
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from stock_common.errors import DomainError
from stock_logger.audit import get_request_id

logger = logging.getLogger(__name__)


def error_payload(code: str, message: str, detail: object | None = None) -> dict:
    body: dict[str, object] = {"code": code, "message": message}
    if detail is not None:
        body["detail"] = detail
    return {"error": body, "request_id": get_request_id()}


def _json(status_code: int, code: str, message: str, detail: object | None = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_payload(code, message, detail))


def register_exception_handlers(app: FastAPI) -> None:
    """Attach the shared error handlers to the application."""

    @app.exception_handler(DomainError)
    async def handle_domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return _json(exc.http_status, exc.code, exc.message, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _json(422, "validation_error", "请求参数校验失败", exc.errors())

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail
        code = "http_error"
        message = detail if isinstance(detail, str) else "请求失败"
        return _json(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return _json(500, "internal_error", "服务内部错误，事务已回滚，请查看服务端诊断日志。")
