"""System status and configuration checks."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from stock_common.runtime_probe import interpreter_report
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.get("/status")
def get_system_status() -> dict:
    return {
        "status": "ok",
        "app_name": settings.app_name,
        "environment": settings.app_env,
        "market_data_provider": settings.market_data_provider,
        "broker_provider": settings.broker_provider,
        "llm_provider": settings.llm_provider,
        "auth_enabled": bool(settings.api_token),
        "market_data_ready": _market_data_ready(),
        "runtime": interpreter_report(),
    }


def _market_data_ready() -> bool:
    """True when the configured market data provider can actually be used."""
    if settings.effective_market_data_provider == "mock":
        return True
    report = interpreter_report()
    return bool(report["dependencies"].get("akshare"))


@router.get("/environment")
def get_environment() -> dict:
    """Full interpreter and dependency report for the init wizard."""
    report = interpreter_report()
    return {
        "runtime": report,
        "market_data_provider": settings.effective_market_data_provider,
        "market_data_ready": _market_data_ready(),
        "watchlist": settings.watchlist_symbols,
    }


@router.get("/config-check")
def get_config_check() -> dict:
    """Report configuration state without leaking secrets."""
    return {
        "environment": settings.app_env,
        "auth_enabled": bool(settings.api_token),
        "llm": {
            "provider": settings.llm_provider,
            "api_key_configured": bool(settings.llm_openai_api_key),
        },
    }


@router.get("/data/status")
def get_data_status(uow: UnitOfWork = Depends(get_uow)) -> dict:
    last_job = uow.sync_jobs.latest()
    return {
        "provider": settings.market_data_provider,
        "last_sync_job": {
            "id": last_job.id if last_job else None,
            "job_type": last_job.job_type if last_job else None,
            "status": last_job.status if last_job else "never_run",
        },
    }
