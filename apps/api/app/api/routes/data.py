"""Data centre endpoints."""

from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException

from app import container
from app.api.deps import get_uow
from app.schemas.data_sync import (
    JobResponse,
    SyncCalendarRequest,
    SyncDailyRequest,
    SyncMasterRequest,
    SyncMinuteRequest,
    SyncRealtimeRequest,
)
from stock_db.repositories.unit_of_work import UnitOfWork
from research_core.pit_universe import PITUniverseService

router = APIRouter()


def _job_to_response(job) -> JobResponse:
    return JobResponse(
        job_id=job.id,
        job_type=job.job_type,
        status=job.status,
        result=json.loads(job.result_json or "{}"),
        error_message=(job.error_message if job.status == "failed" else None),
    )


@router.post("/sync/master", response_model=JobResponse)
def sync_master(payload: SyncMasterRequest, uow: UnitOfWork = Depends(get_uow)) -> JobResponse:
    job = container.data_sync(uow).sync_master(force_full=payload.force_full)
    return _job_to_response(job)


@router.post("/sync/calendar", response_model=JobResponse)
def sync_calendar(payload: SyncCalendarRequest, uow: UnitOfWork = Depends(get_uow)) -> JobResponse:
    job = container.data_sync(uow).sync_calendar(
        start_date=payload.start_date, end_date=payload.end_date
    )
    return _job_to_response(job)


@router.post("/sync/daily", response_model=JobResponse)
def sync_daily(payload: SyncDailyRequest, uow: UnitOfWork = Depends(get_uow)) -> JobResponse:
    job = container.data_sync(uow).sync_daily(
        symbols=payload.symbols,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    return _job_to_response(job)


@router.post("/sync/minute", response_model=JobResponse)
def sync_minute(payload: SyncMinuteRequest, uow: UnitOfWork = Depends(get_uow)) -> JobResponse:
    job = container.data_sync(uow).sync_minute(
        symbols=payload.symbols,
        start_time=payload.start_time,
        end_time=payload.end_time,
    )
    return _job_to_response(job)


@router.post("/sync/realtime", response_model=JobResponse)
def sync_realtime(payload: SyncRealtimeRequest, uow: UnitOfWork = Depends(get_uow)) -> JobResponse:
    job = container.data_sync(uow).sync_realtime(symbols=payload.symbols)
    return _job_to_response(job)


@router.get("/jobs")
def list_jobs(limit: int = 50, uow: UnitOfWork = Depends(get_uow)) -> dict:
    jobs = [_job_to_response(job).model_dump() for job in container.data_sync(uow).list_jobs(limit=limit)]
    return {"items": jobs, "count": len(jobs)}


@router.get("/jobs/{job_id}")
def get_job(job_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    job = container.data_sync(uow).get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return _job_to_response(job).model_dump()


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: int, uow: UnitOfWork = Depends(get_uow)) -> dict:
    job = container.data_sync(uow).retry_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return _job_to_response(job).model_dump()


@router.get("/quality/issues")
def list_quality_issues(limit: int = 100, uow: UnitOfWork = Depends(get_uow)) -> dict:
    items = [
        {
            "id": issue.id,
            "issue_type": issue.issue_type,
            "symbol": issue.symbol,
            "detail": issue.detail,
            "created_at": issue.created_at.isoformat(),
        }
        for issue in container.data_sync(uow).list_quality_issues(limit=limit)
    ]
    return {"items": items, "count": len(items)}


@router.get("/pit-coverage")
def pit_universe_coverage(
    trade_date: date, symbols: str, uow: UnitOfWork = Depends(get_uow)
) -> dict:
    """Report dated ST/industry/market-cap snapshot coverage without current-data fallback."""
    requested_symbols = [item.strip() for item in symbols.split(",") if item.strip()]
    return PITUniverseService(uow).coverage(trade_date, requested_symbols)
