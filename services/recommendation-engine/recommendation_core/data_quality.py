"""Shared hard gates for recommendation input quality."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from statistics import mean

from stock_common.clock import is_trading_session, trading_day, utcnow

MAX_CLOSED_QUOTE_AGE = timedelta(hours=72)
MAX_INTRADAY_QUOTE_AGE = timedelta(minutes=30)
MAX_DAILY_BAR_AGE_DAYS = 12
MIN_DAILY_BARS = 20


def _field(record: object, name: str):
    if isinstance(record, dict):
        return record.get(name)
    return getattr(record, name, None)


def average_daily_range_pct(bars: list[object], period: int = 10) -> float | None:
    """Average daily high-low range as a percent of close; this is not annualised volatility."""
    if period < 1:
        return None
    ranges: list[float] = []
    for bar in bars:
        try:
            high = float(_field(bar, "high"))
            low = float(_field(bar, "low"))
            close = float(_field(bar, "close"))
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(value) for value in (high, low, close)):
            continue
        if close <= 0 or low <= 0 or high < low:
            continue
        ranges.append((high - low) / close * 100.0)
    if len(ranges) < period:
        return None
    return round(mean(ranges[-period:]), 4)


def quote_quality_issue(quote: object, now: datetime | None = None) -> str | None:
    """Return a rejection reason for invalid or stale A-share quotes."""
    try:
        price = float(_field(quote, "price"))
    except (TypeError, ValueError):
        return "实时价格缺失或非数值"
    if not math.isfinite(price) or price <= 0:
        return "实时价格无效"
    quote_time = _field(quote, "quote_time")
    if not isinstance(quote_time, datetime):
        return "缺少行情时间，无法验证新鲜度"
    current = now or utcnow()
    if quote_time.tzinfo is not None:
        quote_time = quote_time.astimezone(timezone.utc).replace(tzinfo=None)
    if current.tzinfo is not None:
        current = current.astimezone(timezone.utc).replace(tzinfo=None)
    age = current - quote_time
    if age < timedelta(minutes=-5):
        return "行情时间晚于当前时间"
    max_age = MAX_INTRADAY_QUOTE_AGE if is_trading_session(current) else MAX_CLOSED_QUOTE_AGE
    if age > max_age:
        return "实时行情已过期"
    return None


def daily_history_quality_issue(bars: list[object], today: date | None = None) -> str | None:
    """Reject insufficient, stale, or structurally invalid daily OHLC history."""
    if len(bars) < MIN_DAILY_BARS:
        return f"有效日线不足{MIN_DAILY_BARS}根"
    current_day = today or trading_day()
    latest_date = _field(bars[-1], "trade_date")
    if isinstance(latest_date, str):
        try:
            latest_date = date.fromisoformat(latest_date)
        except ValueError:
            return "最新日线日期无效"
    if not isinstance(latest_date, date):
        return "缺少最新日线日期"
    if (current_day - latest_date).days > MAX_DAILY_BAR_AGE_DAYS:
        return "最新日线已过期"
    previous_date: date | None = None
    for bar in bars[-MIN_DAILY_BARS:]:
        trade_date = _field(bar, "trade_date")
        if isinstance(trade_date, str):
            try:
                trade_date = date.fromisoformat(trade_date)
            except ValueError:
                return "日线日期格式无效"
        if not isinstance(trade_date, date):
            return "日线日期缺失"
        if previous_date is not None and trade_date <= previous_date:
            return "日线日期重复或顺序异常"
        previous_date = trade_date
        try:
            open_price = float(_field(bar, "open"))
            high = float(_field(bar, "high"))
            low = float(_field(bar, "low"))
            close = float(_field(bar, "close"))
        except (TypeError, ValueError):
            return "日线OHLC字段缺失或非数值"
        values = (open_price, high, low, close)
        if not all(math.isfinite(value) and value > 0 for value in values):
            return "日线OHLC价格无效"
        if high < max(open_price, close, low) or low > min(open_price, close):
            return "日线OHLC区间关系异常"
    return None
