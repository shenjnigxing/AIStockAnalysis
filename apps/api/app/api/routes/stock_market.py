"""Stock chart data endpoints backed by persisted or explicitly adjusted market data."""
from __future__ import annotations

from datetime import datetime, timedelta
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_uow
from data_ingest.market_data import AkshareMarketDataAdapter
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_common.clock import trading_day

router = APIRouter()
_OVERVIEW_CACHE: dict | None = None
_OVERVIEW_CACHE_AT = 0.0
_OVERVIEW_CACHE_TTL_SECONDS = 30


@router.get("/overview")
def market_overview() -> dict:
    """Return a short-cached snapshot for the home-page market overview."""
    global _OVERVIEW_CACHE, _OVERVIEW_CACHE_AT
    now = monotonic()
    if _OVERVIEW_CACHE is not None and now - _OVERVIEW_CACHE_AT < _OVERVIEW_CACHE_TTL_SECONDS:
        return _OVERVIEW_CACHE
    adapter = AkshareMarketDataAdapter()
    result = adapter.fetch_market_overview()
    _OVERVIEW_CACHE = result
    _OVERVIEW_CACHE_AT = monotonic()
    return result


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
        # Minute bars are not reliably pre-populated by the daily sync job.
        # Fetch the requested window on demand from the real upstream so that
        # selecting "five days" does not depend on a manual, tiny 30-minute sync.
        adapter = AkshareMarketDataAdapter()
        upstream_error = ""
        live_bars: list[dict] = []
        session_day = trading_day()
        if provider != "mock":
            if period == "intraday":
                start_time = datetime.combine(session_day, datetime.min.time()).replace(hour=9, minute=0)
            else:
                start_time = datetime.combine(session_day - timedelta(days=10), datetime.min.time())
            end_time = datetime.combine(session_day, datetime.max.time()).replace(microsecond=0)
            try:
                live_bars = adapter.fetch_minute_bars(symbol, start_time, end_time)
            except Exception as exc:
                upstream_error = str(exc)

        # Combine upstream and persisted bars. Public minute endpoints often
        # return only the latest session; using either source alone made the
        # five-day tab appear empty or incomplete after a restart.
        limit = 390 if period == "intraday" else 390 * 5
        stored_rows = uow.minute_bars.recent(symbol, provider, limit=limit)
        merged: dict[str, dict] = {}
        for row in stored_rows:
            merged[row.bar_time.isoformat()] = {
                "time": row.bar_time.isoformat(),
                "open": float(row.open), "high": float(row.high),
                "low": float(row.low), "close": float(row.close),
                "volume": float(row.volume or 0), "amount": float(row.amount or 0),
            }
        for row in live_bars:
            stamp = row["bar_time"].isoformat()
            merged[stamp] = {
                "time": stamp,
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row.get("volume") or 0), "amount": float(row.get("amount") or 0),
            }
        bars = sorted(merged.values(), key=lambda item: item["time"])
        if period == "intraday":
            bars = [bar for bar in bars if bar["time"][:10] == session_day.isoformat()]
        bars = bars[-limit:]
        if live_bars and stored_rows:
            source = f"{adapter.upstream_usage.get('minute', '上游')} + 本地行情库"
            notice = f"已合并{source}分钟行情；分钟线为不复权价格。"
        elif live_bars:
            source = adapter.upstream_usage.get("minute", "实时行情源")
            notice = f"已从{source}获取分钟行情；分钟线为不复权价格。"
        elif bars:
            source = "本地行情库"
            notice = "上游分钟接口暂不可用，当前展示本地已保存的分钟行情；分钟线为不复权价格。"
        elif provider == "mock":
            source = provider
            notice = "当前为模拟行情模式，尚无该标的分钟数据。切换真实行情源并同步分钟行情后查看。"
        else:
            source = provider
            notice = f"暂未取得该周期分钟行情。{upstream_error or '请检查行情数据源后重试。'}"
        if period == "five_day" and bars:
            covered_days = len({bar["time"][:10] for bar in bars})
            if covered_days < 5:
                notice += f" 当前仅覆盖 {covered_days} 个交易日，五日历史尚不完整。"
        return {
            "symbol": symbol, "name": name, "period": period, "adjust": "none",
            "bars": bars, "count": len(bars), "provider": adapter.upstream_usage.get("minute", provider),
            "available": bool(bars), "notice": notice,
        }

    if adjust == "qfq":
        try:
            adapter = AkshareMarketDataAdapter()
            rows = adapter.fetch_daily_bars_adjusted(
                symbol, trading_day() - timedelta(days=1800), trading_day(), "qfq"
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
        bars = bars[-1200:]
        source = adapter.upstream_usage.get("daily_qfq", "AkShare")
        return {
            "symbol": symbol, "name": name, "period": period, "adjust": "qfq",
            "bars": bars, "count": len(bars), "provider": source,
            "available": bool(bars),
            "notice": "" if bars else "上游未返回前复权日线。",
        }

    rows = list(reversed(uow.daily_bars.recent(symbol, provider, limit=1200)))
    source = provider
    upstream_error = ""
    if len(rows) < 30 and provider != "mock":
        adapter = AkshareMarketDataAdapter()
        try:
            fetched = adapter.fetch_daily_bars(
                symbol, trading_day() - timedelta(days=1800), trading_day()
            )
            rows = sorted(fetched, key=lambda row: row["trade_date"])[-1200:]
            source = adapter.upstream_usage.get("daily", "AkShare")
        except Exception as exc:
            upstream_error = str(exc)
    if rows and isinstance(rows[0], dict):
        bars = [
            {
                "time": row["trade_date"].isoformat(),
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row.get("volume") or 0), "amount": float(row.get("amount") or 0),
            }
            for row in rows
        ]
    else:
        bars = [
            {
                "time": row.trade_date.isoformat(),
                "open": float(row.open), "high": float(row.high),
                "low": float(row.low), "close": float(row.close),
                "volume": float(row.volume or 0), "amount": float(row.amount or 0),
            }
            for row in rows
        ]
    notice = (
        "已从本地行情库读取日线数据。"
        if rows and source == provider
        else "已从上游获取日线数据；月K由日线聚合生成。"
        if rows
        else "当前为模拟行情模式，尚无该标的日线数据。"
        if provider == "mock"
        else f"暂未取得该标的日线数据。{upstream_error or '请检查行情数据源或在数据中心同步日线。'}"
    )
    return {
        "symbol": symbol, "name": name, "period": period, "adjust": "none",
        "bars": bars, "count": len(bars), "provider": source,
        "available": bool(bars), "notice": notice,
    }
