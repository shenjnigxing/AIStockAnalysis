"""Time handling for a China A-share trading system.

Design rules
------------
1.  One clock. Every timestamp in the system is produced by utcnow() or
    utc_now_aware(). No module may call datetime.utcnow() directly, which is
    deprecated since Python 3.12 and returns a naive value.
2.  Storage is naive UTC. SQLite has no timezone-aware DATETIME, so persisted
    timestamps stay naive UTC. Conversions happen at the edges.
3.  Business days follow the market timezone. A "trading day" is a date in
    Asia/Shanghai, not in UTC. Using UTC to decide "today" produces
    off-by-one-day errors for every trade placed between 00:00 and 08:00 CST.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

MARKET_TIMEZONE = ZoneInfo("Asia/Shanghai")

#: Continuous auction sessions of the Shanghai/Shenzhen exchanges (CST).
MORNING_SESSION = (time(9, 30), time(11, 30))
AFTERNOON_SESSION = (time(13, 0), time(15, 0))

#: Call auction window that opens the trading day.
CALL_AUCTION_START = time(9, 15)

SESSION_PRE_OPEN = "pre_open"
SESSION_MORNING = "morning"
SESSION_LUNCH_BREAK = "lunch_break"
SESSION_AFTERNOON = "afternoon"
SESSION_CLOSED = "closed"
SESSION_NON_TRADING_DAY = "non_trading_day"


def utc_now_aware() -> datetime:
    """Return the current instant as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def utcnow() -> datetime:
    """Return the current instant as a naive UTC datetime (storage format).

    Use this for every value written to the database so that all persisted
    timestamps share one comparable representation.
    """
    return utc_now_aware().replace(tzinfo=None)


def utc_now_iso() -> str:
    """Return the current instant as an ISO-8601 UTC string."""
    return utc_now_aware().isoformat()


def market_now(tz: ZoneInfo | None = None) -> datetime:
    """Return the current instant expressed in the market timezone."""
    return utc_now_aware().astimezone(tz or MARKET_TIMEZONE)


def trading_day(moment: datetime | None = None, tz: ZoneInfo | None = None) -> date:
    """Return the market-local trading date for the given moment.

    The moment may be naive UTC (the storage format) or timezone-aware. Naive
    values are interpreted as UTC before conversion.
    """
    zone = tz or MARKET_TIMEZONE
    if moment is None:
        return market_now(zone).date()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(zone).date()


def session_phase(moment: datetime | None = None, tz: ZoneInfo | None = None) -> str:
    """Classify the current market session.

    Returns one of pre_open, morning, lunch_break, afternoon, closed or
    non_trading_day. Weekends are treated as non-trading days; exchange
    holidays require the trading calendar table.
    """
    zone = tz or MARKET_TIMEZONE
    if moment is None:
        moment = market_now(zone)
    elif moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc).astimezone(zone)

    if moment.weekday() >= 5:
        return SESSION_NON_TRADING_DAY

    current = moment.time()
    if current < CALL_AUCTION_START:
        return SESSION_CLOSED
    if current < MORNING_SESSION[0]:
        return SESSION_PRE_OPEN
    if current <= MORNING_SESSION[1]:
        return SESSION_MORNING
    if current < AFTERNOON_SESSION[0]:
        return SESSION_LUNCH_BREAK
    if current <= AFTERNOON_SESSION[1]:
        return SESSION_AFTERNOON
    return SESSION_CLOSED


def is_trading_session(moment: datetime | None = None, tz: ZoneInfo | None = None) -> bool:
    """Return True when the market is in a continuous auction session."""
    return session_phase(moment, tz) in {SESSION_MORNING, SESSION_AFTERNOON}


def day_bounds(day: date, tz: ZoneInfo | None = None) -> tuple[datetime, datetime]:
    """Return the (start, end) instants of a market-local calendar day."""
    zone = tz or MARKET_TIMEZONE
    start = datetime.combine(day, time(0, 0), tzinfo=zone)
    return start, start + timedelta(days=1)
