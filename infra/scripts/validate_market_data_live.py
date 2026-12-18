"""Run live AkShare market-data checks without touching the application database.

Usage (PowerShell, from repository root):
  $env:PYTHONPATH = "services\\data-ingest;packages\\common;packages\\config"
  .\\apps\\api\\.venv\\Scripts\\python.exe infra\\scripts\\validate_market_data_live.py

Optional:
  ... validate_market_data_live.py --symbols 600519,000001,300750,688981,830799
  ... validate_market_data_live.py --skip-minute
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, time as daytime, timedelta
from zoneinfo import ZoneInfo

# Force the real provider before importing the settings singleton.
os.environ["MARKET_DATA_PROVIDER"] = "akshare"

from data_ingest.market_data import AkshareMarketDataAdapter  # noqa: E402

DEFAULT_SYMBOLS = ["600519", "601318", "000001", "300750", "688981", "920799"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Live A-share market-data validation")
    parser.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    parser.add_argument("--history-days", type=int, default=45)
    parser.add_argument("--skip-minute", action="store_true")
    parser.add_argument("--minute-date", help="Trading date YYYY-MM-DD; defaults to China today")
    return parser.parse_args()


def minute_window(trade_day: date) -> tuple[datetime, datetime]:
    """Choose a recent intraday window that is likely to exist on the selected day."""
    tz = ZoneInfo("Asia/Shanghai")
    now = datetime.now(tz).replace(tzinfo=None)
    if trade_day == now.date():
        current = now.time()
        if daytime(9, 30) <= current <= daytime(11, 30):
            end = now.replace(second=0, microsecond=0)
            start = max(datetime.combine(trade_day, daytime(9, 30)), end - timedelta(minutes=20))
        elif daytime(13, 0) <= current <= daytime(15, 0):
            end = now.replace(second=0, microsecond=0)
            start = max(datetime.combine(trade_day, daytime(13, 0)), end - timedelta(minutes=20))
        elif current > daytime(15, 0):
            start, end = datetime.combine(trade_day, daytime(14, 30)), datetime.combine(trade_day, daytime(15, 0))
        elif current > daytime(11, 30):
            start, end = datetime.combine(trade_day, daytime(11, 0)), datetime.combine(trade_day, daytime(11, 30))
        else:
            start, end = datetime.combine(trade_day, daytime(9, 30)), datetime.combine(trade_day, daytime(10, 0))
    else:
        start, end = datetime.combine(trade_day, daytime(9, 30)), datetime.combine(trade_day, daytime(10, 0))
    return start, end


def main() -> int:
    args = parse_args()
    symbols = list(dict.fromkeys(item.strip().zfill(6) for item in args.symbols.split(",") if item.strip()))
    if not symbols or any(not item.isdigit() or len(item) != 6 for item in symbols):
        print("ERROR: --symbols 必须是逗号分隔的六位数字代码", file=sys.stderr)
        return 2

    adapter = AkshareMarketDataAdapter()
    report: dict[str, object] = {
        "provider": adapter.provider_name,
        "symbols": symbols,
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "checks": {},
        "errors": [],
    }
    errors: list[str] = report["errors"]  # type: ignore[assignment]

    # Daily bars: test every symbol independently so one unavailable listing
    # does not hide the health of the other exchanges.
    end_day = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    start_day = end_day - timedelta(days=max(7, args.history_days))
    daily_results = []
    for symbol in symbols:
        started = time.perf_counter()
        try:
            rows = adapter.fetch_daily_bars(symbol, start_day, end_day)
            in_range = [row for row in rows if start_day <= row["trade_date"] <= end_day]
            invalid_ohlc = [
                row for row in in_range
                if row["open"] <= 0 or row["high"] <= 0 or row["low"] <= 0 or row["close"] <= 0
                or row["high"] < max(row["open"], row["close"], row["low"])
                or row["low"] > min(row["open"], row["close"], row["high"])
            ]
            ok = bool(in_range) and not invalid_ohlc
            daily_results.append({
                "symbol": symbol, "ok": ok, "rows": len(rows), "in_range_rows": len(in_range),
                "first_date": str(min((r["trade_date"] for r in in_range), default="")),
                "last_date": str(max((r["trade_date"] for r in in_range), default="")),
                "upstream": adapter.upstream_usage.get("daily"),
                "elapsed_seconds": round(time.perf_counter() - started, 2),
                "invalid_ohlc_rows": len(invalid_ohlc),
            })
            if not ok:
                errors.append(f"daily {symbol}: no valid rows in requested range or invalid OHLC")
        except Exception as exc:
            daily_results.append({
                "symbol": symbol, "ok": False, "error": f"{type(exc).__name__}: {exc}",
                "elapsed_seconds": round(time.perf_counter() - started, 2),
            })
            errors.append(f"daily {symbol}: {type(exc).__name__}: {exc}")
    report["checks"]["daily"] = daily_results  # type: ignore[index]

    # Realtime: one provider snapshot, then filter to the requested universe.
    started = time.perf_counter()
    try:
        quotes = adapter.fetch_realtime_quotes(symbols)
        quote_map = {row["symbol"]: row for row in quotes}
        realtime_results = []
        for symbol in symbols:
            quote = quote_map.get(symbol)
            valid = bool(quote) and quote["price"] > 0
            realtime_results.append({
                "symbol": symbol, "ok": valid,
                "price": quote["price"] if quote else None,
                "change_pct": quote["change_pct"] if quote else None,
            })
            if not valid:
                errors.append(f"realtime {symbol}: quote missing or non-positive")
        report["checks"]["realtime"] = {
            "ok": bool(quotes) and len(quote_map) == len(symbols),
            "upstream": adapter.upstream_usage.get("realtime"),
            "matched": len(quote_map), "requested": len(symbols),
            "elapsed_seconds": round(time.perf_counter() - started, 2),
            "symbols": realtime_results,
        }
    except Exception as exc:
        report["checks"]["realtime"] = {  # type: ignore[index]
            "ok": False, "error": f"{type(exc).__name__}: {exc}",
            "elapsed_seconds": round(time.perf_counter() - started, 2),
        }
        errors.append(f"realtime: {type(exc).__name__}: {exc}")

    # Minute bars: use one liquid Shanghai and one Shenzhen name to verify
    # exchange-prefix mapping and actual timestamp filtering.
    if not args.skip_minute:
        trade_day = date.fromisoformat(args.minute_date) if args.minute_date else datetime.now(ZoneInfo("Asia/Shanghai")).date()
        minute_start, minute_end = minute_window(trade_day)
        minute_results = []
        for symbol in [item for item in ("600519", "000001") if item in symbols] or symbols[:2]:
            started = time.perf_counter()
            try:
                rows = adapter.fetch_minute_bars(symbol, minute_start, minute_end)
                in_range = [row for row in rows if minute_start <= row["bar_time"] <= minute_end]
                ok = bool(in_range) and all(row["close"] > 0 for row in in_range)
                minute_results.append({
                    "symbol": symbol, "ok": ok, "rows": len(rows), "in_range_rows": len(in_range),
                    "first_time": str(min((r["bar_time"] for r in in_range), default="")),
                    "last_time": str(max((r["bar_time"] for r in in_range), default="")),
                    "requested_start": minute_start.isoformat(),
                    "requested_end": minute_end.isoformat(),
                    "upstream": adapter.upstream_usage.get("minute"),
                    "elapsed_seconds": round(time.perf_counter() - started, 2),
                })
                if not ok:
                    errors.append(f"minute {symbol}: no valid bars in requested window")
            except Exception as exc:
                minute_results.append({
                    "symbol": symbol, "ok": False, "error": f"{type(exc).__name__}: {exc}",
                    "elapsed_seconds": round(time.perf_counter() - started, 2),
                })
                errors.append(f"minute {symbol}: {type(exc).__name__}: {exc}")
        report["checks"]["minute"] = minute_results  # type: ignore[index]

    report["upstream_usage"] = adapter.upstream_usage
    report["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    report["ok"] = not errors
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
