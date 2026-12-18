"""Stock chart data endpoints backed by persisted or explicitly adjusted market data."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_uow
from data_ingest.market_data import AkshareMarketDataAdapter
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_common.clock import trading_day

router = APIRouter()


@router.get("/{symbol}/chart")
def stock_chart(
    symbol: str,
    period: str = "day",
    adjust: str = "none",
    uow: UnitOfWork = Depends(get_uow),
) -> dict:
    """Return OHLCV bars. QFQ is fetched from the upstream adjustment calculation."""
    symbol = symbol.strip().zfill(6)
    if period not in {"intraday", "five_day", "day", "month"}:
        raise HTTPException(status_code=400, detail="unsupported chart period")
    if adjust not in {"none", "qfq"}:
        raise HTTPException(status_code=400, detail="adjust must be none or qfq")
    if adjust == "qfq" and period in {"intraday", "five_day"}:
        raise HTTPException(status_code=400, detail="前复权仅适用于日K/月K；分钟线暂按原始价格展示。")

    name = uow.stock_master.names_by_symbols([symbol]).get(symbol, "")
    provider = settings.effective_market_data_provider
    if period in {"intraday", "five_day"}:
        limit = 390 if period == "intraday" else 1950
        rows = uow.minute_bars.recent(symbol, provider, limit=limit)
        bars = [
            {
                "time": row.bar_time.isoformat(),
                "open": float(row.open), "high": float(row.high),
                "low": float(row.low), "close": float(row.close),
                "volume": float(row.volume or 0), "amount": float(row.amount or 0),
            }
            for row in rows
        ]
        return {
            "symbol": symbol, "name": name, "period": period, "adjust": "none",
            "bars": bars, "count": len(bars), "provider": provider,
            "available": bool(bars),
            "notice": "" if bars else "本地尚无该周期分钟线。请先在数据中心同步分钟行情；系统不会用模拟数据填充真实行情。",
        }

    if adjust == "qfq":
        try:
            adapter = AkshareMarketDataAdapter()
            rows = adapter.fetch_daily_bars_adjusted(
                symbol, trading_day() - timedelta(days=900), trading_day(), "qfq"
            )
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=f"前复权行情暂不可用：{exc}",
            ) from exc
        bars = [
            {
                "time": row["trade_date"].isoformat(),
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row.get("volume") or 0), "amount": float(row.get("amount") or 0),
            }
            for row in rows
        ]
        bars = bars[-260:]
        source = adapter.upstream_usage.get("daily_qfq", "AkShare")
        return {
            "symbol": symbol, "name": name, "period": period, "adjust": "qfq",
            "bars": bars, "count": len(bars), "provider": source,
            "available": bool(bars),
            "notice": "" if bars else "上游未返回前复权日线。",
        }

    rows = list(reversed(uow.daily_bars.recent(symbol, provider, limit=260)))
    bars = [
        {
            "time": row.trade_date.isoformat(),
            "open": float(row.open), "high": float(row.high),
            "low": float(row.low), "close": float(row.close),
            "volume": float(row.volume or 0), "amount": float(row.amount or 0),
        }
        for row in rows
    ]
    return {
        "symbol": symbol, "name": name, "period": period, "adjust": "none",
        "bars": bars, "count": len(bars), "provider": provider,
        "available": bool(bars),
        "notice": "" if bars else "本地尚无该标的日线数据。请先在数据中心同步日线行情。",
    }
