"""Point-in-time access and coverage gates for daily market-state evidence."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from stock_db.repositories.unit_of_work import UnitOfWork


class MarketStateCoverageError(ValueError):
    """Raised when daily market-state evidence is missing or not yet available."""


class MarketStatePITService:
    """Resolve market regime only from snapshots published by each decision cutoff."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    def coverage(
        self, available_as_of_by_date: dict[date, datetime]
    ) -> dict[str, Any]:
        requested = sorted(available_as_of_by_date)
        if not requested:
            return {
                "status": "insufficient",
                "requested_count": 0,
                "complete_count": 0,
                "missing_trade_dates": [],
                "not_yet_published": [],
            }

        missing: list[str] = []
        not_published: list[str] = []
        complete = 0
        for trade_date in requested:
            cutoff = available_as_of_by_date[trade_date]
            if type(trade_date) is not date or not isinstance(cutoff, datetime):
                raise ValueError("market-state coverage requires date to datetime cutoffs")
            row = self.uow.market_state_snapshots.by_trade_date(trade_date)
            label = trade_date.isoformat()
            if row is None:
                missing.append(label)
                continue
            if row.published_at > cutoff or row.source_as_of_at > cutoff:
                not_published.append(label)
                continue
            complete += 1

        status = "complete" if complete == len(requested) else "insufficient"
        return {
            "status": status,
            "requested_count": len(requested),
            "complete_count": complete,
            "coverage_ratio": round(complete / len(requested), 4),
            "missing_trade_dates": missing,
            "not_yet_published": not_published,
        }

    def require_for_dates(
        self, available_as_of_by_date: dict[date, datetime]
    ) -> dict[date, Any]:
        report = self.coverage(available_as_of_by_date)
        if report["status"] != "complete":
            raise MarketStateCoverageError(
                "逐日市场状态 PIT 覆盖不足；缺失日期或发布时间晚于决策截止时间，"
                "禁止沿用当前市场状态或静默填充。"
            )
        result = {}
        for trade_date, cutoff in available_as_of_by_date.items():
            row = self.uow.market_state_snapshots.for_date_as_of(trade_date, cutoff)
            if row is None:
                raise MarketStateCoverageError(
                    f"{trade_date.isoformat()} 市场状态快照在决策截止时间不可用。"
                )
            result[trade_date] = row
        return result
