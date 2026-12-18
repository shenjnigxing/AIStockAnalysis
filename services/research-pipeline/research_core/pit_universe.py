"""Point-in-time universe coverage checks.

This service never backfills historical facts from today's StockMaster row.
A date is eligible only when every requested symbol has a complete snapshot
whose source_as_of_date exactly matches the requested trading date.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

from stock_db.repositories.unit_of_work import UnitOfWork


class PITUniverseCoverageError(ValueError):
    """Raised when a historical universe cannot be proven complete."""


def _snapshot_missing_fields(snapshot: Any, trade_date: date) -> list[str]:
    missing: list[str] = []
    if snapshot.is_st is None:
        missing.append("is_st")
    if not str(snapshot.industry_standard or "").strip():
        missing.append("industry_standard")
    if not str(snapshot.industry_code or "").strip():
        missing.append("industry_code")
    if not str(snapshot.industry_name or "").strip():
        missing.append("industry_name")
    if snapshot.source_as_of_date != trade_date:
        missing.append("source_as_of_date")
    if str(snapshot.source_provider or "unknown") == "unknown":
        missing.append("source_provider")
    if str(snapshot.upstream_provider or "unknown") == "unknown":
        missing.append("upstream_provider")
    for field in ("total_market_cap", "float_market_cap"):
        value = getattr(snapshot, field, None)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) <= 0
        ):
            missing.append(field)
    total = snapshot.total_market_cap
    floating = snapshot.float_market_cap
    if (
        isinstance(total, (int, float))
        and not isinstance(total, bool)
        and isinstance(floating, (int, float))
        and not isinstance(floating, bool)
        and math.isfinite(float(total))
        and math.isfinite(float(floating))
        and float(floating) > float(total)
    ):
        missing.append("float_market_cap_gt_total_market_cap")
    return missing


class PITUniverseService:
    """Auditable access to date-specific ST, industry and market-cap facts."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    def coverage(self, trade_date: date, symbols: list[str]) -> dict[str, Any]:
        requested = sorted({str(symbol).strip() for symbol in symbols if str(symbol).strip()})
        if not requested:
            return {
                "trade_date": trade_date.isoformat(),
                "status": "insufficient",
                "requested_count": 0,
                "complete_count": 0,
                "coverage_ratio": 0.0,
                "missing_snapshot_symbols": [],
                "incomplete_snapshots": [],
                "reason": "未提供待验证证券，不能证明 PIT 股票池覆盖率。",
            }

        rows = self.uow.security_pit_snapshots.for_date(trade_date, requested)
        by_symbol = {row.symbol: row for row in rows}
        missing = [symbol for symbol in requested if symbol not in by_symbol]
        incomplete = []
        for symbol in requested:
            snapshot = by_symbol.get(symbol)
            if snapshot is None:
                continue
            fields = _snapshot_missing_fields(snapshot, trade_date)
            if fields:
                incomplete.append({"symbol": symbol, "missing_fields": fields})

        complete_count = len(requested) - len(missing) - len(incomplete)
        ratio = complete_count / len(requested)
        status = "complete" if complete_count == len(requested) else "insufficient"
        return {
            "trade_date": trade_date.isoformat(),
            "status": status,
            "requested_count": len(requested),
            "complete_count": complete_count,
            "coverage_ratio": round(ratio, 4),
            "missing_snapshot_symbols": missing,
            "incomplete_snapshots": incomplete,
            "reason": "" if status == "complete" else "PIT 股票池覆盖不足；禁止使用当前证券主数据回填历史。",
        }

    def require_complete(self, trade_date: date, symbols: list[str]) -> dict[str, Any]:
        report = self.coverage(trade_date, symbols)
        if report["status"] != "complete":
            raise PITUniverseCoverageError(report["reason"])
        return report
