"""Stock chart data endpoints backed only by persisted market data."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_uow
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork

router = APIRouter()


@router.get("/{symbol}/chart")
def stock_chart(symbol: str, period: str = "day", uow: UnitOfWork = Depends(get_uow)) -> dict:
    """Return persisted OHLCV bars for intraday, five-day, daily or monthly views."""
    symbol = symbol.strip().zfill(6)
    if period not in {"intraday", "five_day", "day", "month"}:
        raise HTTPException(status_code=400, detail="unsupported chart period")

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
            "symbol": symbol, "name": name, "period": period,
            "bars": bars, "count": len(bars), "provider": provider,
            "available": bool(bars),
            "notice": "" if bars else "本地尚无该周期分钟线。请先在数据中心同步分钟行情；系统不会用模拟数据填充真实行情。",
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
        "symbol": symbol, "name": name, "period": period,
        "bars": bars, "count": len(bars), "provider": provider,
        "available": bool(bars),
        "notice": "" if bars else "本地尚无该标的日线数据。请先在数据中心同步日线行情。",
    }
