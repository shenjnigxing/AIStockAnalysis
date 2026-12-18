"""Application entry point.

The API layer owns HTTP concerns only: routing, validation, error mapping and
the request identifier. Business rules live in services/, persistence in
packages/db.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import api_router
from app.core.errors import register_exception_handlers
from stock_common.clock import utc_now_iso
from stock_common.runtime_probe import dependency_hint, interpreter_report
from stock_config.settings import settings
from stock_db.migrations import init_db
from stock_logger.audit import set_request_id
from stock_logger.logging import configure_logging

logger = logging.getLogger(__name__)


def _warn_on_environment_problems() -> None:
    """Report, at startup, when the process cannot reach its real data source.

    The API used to fail later with a bare "AkShare is not installed" even
    though the package was installed - the worker simply ran on the wrong
    interpreter. Saying so once, at startup, saves an hour of guessing.
    """
    report = interpreter_report()
    provider = settings.effective_market_data_provider
    if provider != "akshare":
        return
    if report["dependencies"].get("akshare"):
        logger.info(
            "行情数据源 akshare 可用，解释器 %s", report["python_executable"]
        )
        return
    logger.error(
        "行情数据源配置为 akshare，但当前解释器无法导入 akshare。%s",
        dependency_hint("akshare"),
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging(settings.log_level)
    init_db()
    _warn_on_environment_problems()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Personal stock research, recommendation, backtest and trading assistant",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
register_exception_handlers(app)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    """Bind a request identifier to the whole call, including audit entries."""
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    set_request_id(request_id)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "timestamp": utc_now_iso()}


@app.get("/version")
def version() -> dict:
    return {"version": settings.app_version}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("API_HOST", "0.0.0.0"),
        port=int(os.getenv("API_PORT", "8000")),
    )
