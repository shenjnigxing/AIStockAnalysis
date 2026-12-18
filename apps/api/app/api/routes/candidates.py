"""Candidate pool endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import container
from app.api.deps import get_uow
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


def _items(rows) -> list[dict]:
    return [
        {"symbol": row.symbol, "base_score": row.base_score, "rank_no": row.rank_no}
        for row in rows
    ]


@router.get("/latest")
def latest_candidates(uow: UnitOfWork = Depends(get_uow)) -> dict:
    items = _items(container.screener(uow).latest_candidates())
    return {"items": items, "count": len(items)}


@router.get("/top100")
def top100(uow: UnitOfWork = Depends(get_uow)) -> dict:
    items = _items(container.screener(uow).top100())
    return {"items": items, "count": len(items)}
