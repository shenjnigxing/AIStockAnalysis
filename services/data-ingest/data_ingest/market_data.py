"""Market data adapters.

Provider selection is explicit: MARKET_DATA_PROVIDER=akshare uses the real
AkShare endpoints, MARKET_DATA_PROVIDER=mock uses deterministic fixtures for
demos and tests. The real provider fails closed on connection or parsing
errors instead of silently fabricating prices.

Upstream strategy
-----------------
AkShare fans out to several public upstreams and any one of them can ban the
caller IP for a few minutes (东方财富 push2 is the most aggressive). AkShare
also renames endpoints between releases, so a pinned version can lose a
function that used to exist.

The adapter therefore:

* resolves every endpoint by name with a legacy fallback, so a renamed
  AkShare release does not break the pipeline;
* selects a per-data-kind upstream priority: Sina first for daily bars, Eastmoney first for minute history (with Sina
  fallback), while retaining Eastmoney first for realtime quotes and master data;
* validates returned minute timestamps against the requested interval before
  accepting an upstream, because Sina only exposes recent trading-day minutes;
* never fabricates prices. When every upstream fails the call raises with
  the per-upstream diagnostics attached.

The adapter never falls back to the mock fixtures while the real provider is
selected: a demo price must never be mistaken for a quote.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterable

from stock_common.clock import utcnow
from stock_common.runtime_probe import dependency_hint
from stock_config.settings import settings

logger = logging.getLogger(__name__)

#: Canonical daily bar fields and the upstream column names that may carry
#: them. AkShare renamed columns over time, so the lookup is tolerant.
DAILY_COLUMNS: dict[str, tuple[str, ...]] = {
    "trade_date": ("日期", "date"),
    "open": ("开盘", "open"),
    "high": ("最高", "high"),
    "low": ("最低", "low"),
    "close": ("收盘", "close"),
    "volume": ("成交量", "volume"),
    "amount": ("成交额", "amount"),
}

MINUTE_COLUMNS: dict[str, tuple[str, ...]] = {
    "bar_time": ("时间", "day"),
    "open": ("开盘", "open"),
    "high": ("最高", "high"),
    "low": ("最低", "low"),
    "close": ("收盘", "close"),
    "volume": ("成交量", "volume"),
    "amount": ("成交额", "amount"),
}

SPOT_COLUMNS: dict[str, tuple[str, ...]] = {
    "symbol": ("代码", "symbol", "code"),
    "name": ("名称", "name"),
    "price": ("最新价", "price", "trade"),
    "change_pct": ("涨跌幅", "changepercent", "change_pct"),
    "volume": ("成交量", "volume"),
    "amount": ("成交额", "amount"),
}

#: Human readable labels used in error messages.
KIND_LABELS = {
    "master": "证券主数据",
    "daily": "日线行情",
    "realtime": "实时行情",
    "minute": "分钟行情",
}


def _symbol_seed(symbol: str) -> int:
    """Stable pseudo-random seed derived from the symbol code."""
    return sum((index + 1) * ord(char) for index, char in enumerate(symbol))


def market_prefix(symbol: str) -> str:
    """Infer the exchange prefix (sh/sz/bj) from a bare 6 digit code."""
    code = symbol.strip().zfill(6)
    if code.startswith(("60", "68", "90", "50", "51", "58", "11", "13")):
        return "sh"
    if code.startswith(("00", "30", "15", "16", "18", "12", "20")):
        return "sz"
    if code.startswith(("4", "8", "92")):
        return "bj"
    return "sh"


def market_name(symbol: str) -> str:
    """Exchange label used by the securities master table."""
    return {"sh": "SH", "sz": "SZ", "bj": "BJ"}[market_prefix(symbol)]


def _find_column(columns: Iterable[str], table: dict[str, tuple[str, ...]], canonical: str) -> str | None:
    """Return the first upstream column that carries the canonical field."""
    available = set(columns)
    for candidate in table[canonical]:
        if candidate in available:
            return candidate
    return None


def _to_float(value: Any) -> float:
    """Best effort numeric conversion; unusable values become 0.0."""
    if value is None:
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:  # NaN
        return 0.0
    return number


def _to_optional_bool(value: Any) -> bool | None:
    """Parse explicit suspension flags; unknown values remain unknown."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "是", "停牌", "已停牌"}:
        return True
    if text in {"0", "false", "no", "n", "否", "正常", "未停牌"}:
        return False
    return None


def _to_date(value: Any) -> date | None:
    """Parse the date formats the upstreams use."""
    text = str(value).strip()
    if not text:
        return None
    head = text.replace("T", " ").split(" ")[0]
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(head, fmt).date()
        except ValueError:
            continue
    return None


def _to_datetime(value: Any) -> datetime | None:
    """Parse a bar timestamp."""
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    parsed = _to_date(text)
    return datetime.combine(parsed, datetime.min.time()) if parsed else None


def _attach_market_quality(result: dict[str, Any]) -> dict[str, Any]:
    """Attach source-level availability metadata without mistaking fetch time for quote time."""
    markets: list[dict[str, Any]] = []
    for key, label in (("ashares", "A股全市场"), ("global_indices", "全球主要指数"), ("precious_metals", "贵金属")):
        payload = result.get(key) or {}
        items = payload.get("items") or []
        available = bool(payload.get("available"))
        quote_types = {item.get("quote_type") for item in items if isinstance(item, dict)}
        record_count = int(payload.get("total", len(items)) or 0)
        expected_count = {"global_indices": 5, "precious_metals": 2}.get(key)
        if not available:
            state, state_label = "unavailable", "暂不可用"
        elif "daily_close" in quote_types:
            state, state_label = "delayed", "历史收盘数据"
        elif expected_count is not None and record_count < expected_count:
            state, state_label = "partial", "覆盖不完整"
        else:
            state, state_label = "available", "行情快照可用"
        markets.append({
            "key": key, "label": label, "state": state, "state_label": state_label,
            "source": payload.get("source") or "未取得数据源",
            "record_count": record_count, "expected_count": expected_count,
            "checked_at": payload.get("captured_at") or result.get("captured_at"),
            "notice": payload.get("notice") or "",
        })
    available_count = sum(item["state"] != "unavailable" for item in markets)
    degraded = any(item["state"] != "available" for item in markets)
    status = "unavailable" if available_count == 0 else "degraded" if degraded else "healthy"
    result["data_quality"] = {
        "status": status, "checked_at": result.get("captured_at"),
        "available_markets": available_count, "total_markets": len(markets),
        "markets": markets,
        "warnings": [f'{item["label"]}：{item["notice"] or item["state_label"]}' for item in markets if item["state"] != "available"],
        "timestamp_semantics": "checked_at 是本次接口采集时间，不代表每条行情的实际成交时间。",
    }
    return result


def _resolve(ak: Any, *names: str) -> tuple[Callable[..., Any] | None, str]:
    """Resolve an AkShare endpoint by name, honouring legacy aliases."""
    for name in names:
        candidate = getattr(ak, name, None)
        if callable(candidate):
            return candidate, name
    return None, ""


def _spot_eastmoney(ak: Any) -> Any:
    fn, _ = _resolve(ak, "stock_zh_a_spot_em")
    if fn is None:
        raise AttributeError("akshare 未提供东方财富实时行情接口 stock_zh_a_spot_em")
    return fn()


def _spot_sina(ak: Any) -> Any:
    fn, _ = _resolve(ak, "stock_zh_a_spot_sina")
    if fn is None:
        raise AttributeError("akshare 未提供新浪实时行情接口 stock_zh_a_spot_sina")
    return fn()


def _daily_eastmoney(ak: Any, symbol: str, start: str, end: str) -> Any:
    fn, _ = _resolve(ak, "stock_zh_a_hist_em", "stock_zh_a_hist")
    if fn is None:
        raise AttributeError("akshare 未提供 A 股日线接口 stock_zh_a_hist_em")
    return fn(symbol=symbol, period="daily", start_date=start, end_date=end, adjust="")


def _daily_sina(ak: Any, symbol: str, start: str, end: str) -> Any:
    fn, _ = _resolve(ak, "stock_zh_a_hist_sina")
    if fn is None:
        raise AttributeError("akshare 未提供新浪日线接口 stock_zh_a_hist_sina")
    return fn(
        symbol=f"{market_prefix(symbol)}{symbol}",
        period="daily",
        start_date=start,
        end_date=end,
        adjust="",
    )


def _daily_tencent(ak: Any, symbol: str, start: str, end: str) -> Any:
    fn, _ = _resolve(ak, "stock_zh_a_hist_tx")
    if fn is None:
        raise AttributeError("akshare 未提供腾讯日线接口 stock_zh_a_hist_tx")
    return fn(symbol=f"{market_prefix(symbol)}{symbol}", start_date=start, end_date=end, adjust="")


def _minute_sina(ak: Any, symbol: str, start: str, end: str) -> Any:
    fn, _ = _resolve(ak, "stock_zh_a_hist_min_sina")
    if fn is None:
        raise AttributeError("akshare 未提供新浪分钟线接口 stock_zh_a_hist_min_sina")
    return fn(symbol=f"{market_prefix(symbol)}{symbol}", period="1", adjust="")


def _minute_eastmoney(ak: Any, symbol: str, start: str, end: str) -> Any:
    fn, _ = _resolve(ak, "stock_zh_a_hist_min_em")
    if fn is None:
        raise AttributeError("akshare 未提供东方财富分钟线接口 stock_zh_a_hist_min_em")
    return fn(symbol=symbol, period="1", start_date=start, end_date=end, adjust="")


@dataclass(frozen=True)
class Upstream:
    """One public data source and the way to reach it."""

    name: str
    fetchers: dict[str, Callable[[Any, str, str, str], Any]]


#: Available upstream adapters. Per-kind priority is explicit below so an
#: unverified Sina spot endpoint does not displace the working Eastmoney quote.
UPSTREAMS: tuple[Upstream, ...] = (
    Upstream(
        name="eastmoney",
        fetchers={
            "master": lambda ak, s, st, en: _spot_eastmoney(ak),
            "daily": lambda ak, s, st, en: _daily_eastmoney(ak, s, st, en),
            "realtime": lambda ak, s, st, en: _spot_eastmoney(ak),
            "minute": lambda ak, s, st, en: _minute_eastmoney(ak, s, st, en),
        },
    ),
    Upstream(
        name="sina",
        fetchers={
            "master": lambda ak, s, st, en: _spot_sina(ak),
            "daily": lambda ak, s, st, en: _daily_sina(ak, s, st, en),
            "realtime": lambda ak, s, st, en: _spot_sina(ak),
            "minute": lambda ak, s, st, en: _minute_sina(ak, s, st, en),
        },
    ),
    Upstream(
        name="tencent",
        fetchers={
            "daily": lambda ak, s, st, en: _daily_tencent(ak, s, st, en),
        },
    ),
)

UPSTREAM_PRIORITY: dict[str, tuple[str, ...]] = {
    "master": ("eastmoney", "sina"),
    "realtime": ("eastmoney", "sina"),
    "daily": ("sina", "tencent", "eastmoney"),
    "minute": ("eastmoney", "sina"),
}


class AkshareMarketDataAdapter:
    """AkShare-backed market data adapter with an explicit mock mode."""

    def __init__(self) -> None:
        self._ak = None
        self._import_error = ""
        try:
            import akshare as ak  # type: ignore

            self._ak = ak
        except Exception as exc:
            self._import_error = f"{type(exc).__name__}: {exc}"
        self._upstream_usage: dict[str, str] = {}

    @property
    def mock_enabled(self) -> bool:
        return settings.effective_market_data_provider == "mock"

    @property
    def provider_name(self) -> str:
        return "mock" if self.mock_enabled else "akshare"

    @property
    def upstream_usage(self) -> dict[str, str]:
        """Which upstream served the last fetch of each kind."""
        return dict(self._upstream_usage)


    # ------------------------------------------------------------------
    # upstream plumbing
    # ------------------------------------------------------------------
    def _missing_dependency_message(self) -> str:
        detail = f"AkShare 导入异常：{self._import_error}。" if self._import_error else ""
        return (
            "AkShare 未安装或不可用，无法获取真实行情。"
            + detail
            + dependency_hint("akshare")
        )

    def _failure_message(self, kind: str, failures: list[str]) -> str:
        label = KIND_LABELS.get(kind, kind)
        detail = "；".join(failures) if failures else "没有可用的上游接口"
        return (
            f"AkShare {label}获取失败，已尝试全部上游：{detail}。"
            "若提示限流或连接被关闭，请稍后重试，并检查本机代理与网络设置。"
        )

    def _attempt(
        self,
        kind: str,
        symbol: str = "",
        start: str = "",
        end: str = "",
        accept: Callable[[Any], bool] | None = None,
    ) -> tuple[Any, str]:
        """Run the fetch against every upstream until one answers and validates."""
        if self._ak is None:
            raise RuntimeError(self._missing_dependency_message())

        priority = UPSTREAM_PRIORITY.get(kind, ())
        rank = {name: index for index, name in enumerate(priority)}
        candidates = sorted(
            (item for item in UPSTREAMS if kind in item.fetchers),
            key=lambda item: rank.get(item.name, len(rank)),
        )
        failures: list[str] = []
        interval = max(0.0, settings.market_data_request_interval)
        for index, upstream in enumerate(candidates):
            if index and interval:
                time.sleep(interval)
            try:
                frame = upstream.fetchers[kind](self._ak, symbol, start, end)
                if accept is not None and not accept(frame):
                    raise ValueError("返回数据为空或不覆盖请求的时间范围")
            except Exception as exc:
                failures.append(f"{upstream.name}: {type(exc).__name__}: {exc}")
                logger.warning(
                    "Market data upstream %s failed for %s: %s: %s",
                    upstream.name,
                    kind,
                    type(exc).__name__,
                    exc,
                )
                continue
            self._upstream_usage[kind] = upstream.name
            return frame, upstream.name
        raise RuntimeError(self._failure_message(kind, failures))

    def _column_or_raise(self, columns: Iterable[str], table: dict[str, tuple[str, ...]], canonical: str, upstream: str) -> str:
        found = _find_column(columns, table, canonical)
        if found is None:
            expected = "/".join(table[canonical])
            raise RuntimeError(
                f"{upstream} 返回的行情缺少 {canonical} 字段（期望列名：{expected}），"
                "可能上游接口结构已变更，请更新适配器。"
            )
        return found

    def _symbol_text(self, row: Any, column: str) -> str:
        text = str(row[column]).strip().lower()
        for prefix in ("sh", "sz", "bj"):
            if text.startswith(prefix) and text[2:].isdigit():
                text = text[2:]
                break
        if not text.isdigit():
            return ""
        return text.zfill(6)


    # ------------------------------------------------------------------
    # securities master
    # ------------------------------------------------------------------
    def fetch_stock_master(self) -> list[dict]:
        if self.mock_enabled:
            return [
                {"symbol": "000001", "name": "平安银行", "market": "SZ", "is_active": True},
                {"symbol": "600000", "name": "浦发银行", "market": "SH", "is_active": True},
                {"symbol": "600519", "name": "贵州茅台", "market": "SH", "is_active": True},
            ]
        frame, upstream = self._attempt("master")
        columns = list(frame.columns)
        symbol_col = self._column_or_raise(columns, SPOT_COLUMNS, "symbol", upstream)
        name_col = self._column_or_raise(columns, SPOT_COLUMNS, "name", upstream)
        rows: list[dict] = []
        seen: set[str] = set()
        for _, row in frame.iterrows():
            symbol = self._symbol_text(row, symbol_col)
            if not symbol or symbol in seen:
                continue
            name = str(row[name_col]).strip()
            if not name:
                continue
            seen.add(symbol)
            rows.append(
                {
                    "symbol": symbol,
                    "name": name,
                    "market": market_name(symbol),
                    "is_active": True,
                }
            )
        if not rows:
            raise RuntimeError(f"{upstream} 未返回任何证券主数据。")
        return rows


    # ------------------------------------------------------------------
    # trading calendar
    # ------------------------------------------------------------------
    def fetch_trading_calendar(self, start_date: date, end_date: date) -> list[dict]:
        if self.mock_enabled:
            rows = []
            cursor = start_date
            while cursor <= end_date:
                rows.append({"trade_date": cursor, "is_open": cursor.weekday() < 5})
                cursor += timedelta(days=1)
            return rows
        if self._ak is None:
            raise RuntimeError(self._missing_dependency_message())
        fn, endpoint = _resolve(
            self._ak, "calendar_trade_date_hist_sina", "tool_trade_date_hist_sina"
        )
        if fn is None:
            raise RuntimeError(
                "akshare 未提供交易日历接口 calendar_trade_date_hist_sina。"
            )
        try:
            frame = fn()
        except Exception as exc:
            raise RuntimeError(
                f"AkShare 交易日历获取失败（{endpoint}）：{type(exc).__name__}: {exc}"
            ) from exc
        if frame is None or frame.empty:
            raise RuntimeError("AkShare 交易日历返回空数据。")
        dates = {
            value.date() if hasattr(value, "date") else value
            for value in frame["trade_date"].tolist()
        }
        return [
            {"trade_date": cursor, "is_open": cursor in dates}
            for cursor in (
                start_date + timedelta(days=i)
                for i in range((end_date - start_date).days + 1)
            )
        ]


    # ------------------------------------------------------------------
    # bars and quotes
    # ------------------------------------------------------------------
    def fetch_daily_bars(self, symbol: str, start_date: date, end_date: date) -> list[dict]:
        if self.mock_enabled:
            rows = []
            cursor = start_date
            seed = _symbol_seed(symbol)
            price = 8.0 + (seed % 2000) / 100.0
            drift = ((seed % 9) - 4) / 1000.0
            index = 0
            while cursor <= end_date:
                if cursor.weekday() >= 5:
                    # The exchange is closed at the weekend.
                    cursor += timedelta(days=1)
                    continue
                open_price = round(max(0.5, price), 2)
                close_price = round(max(0.5, price * (1 + drift)), 2)
                high_price = round(max(open_price, close_price) * 1.01, 2)
                low_price = round(min(open_price, close_price) * 0.99, 2)
                volume = 20000.0 + (seed % 500) * 350.0 + index * 120.0
                rows.append(
                    {
                        "symbol": symbol,
                        "trade_date": cursor,
                        "open": open_price,
                        "high": high_price,
                        "low": low_price,
                        "close": close_price,
                        "volume": volume,
                        "amount": round(close_price * volume, 2),
                        "is_suspended": False,
                        "limit_up_price": None,
                        "limit_down_price": None,
                        "limit_rule_source": "unknown",
                        "limit_rule_version": "unknown",
                    }
                )
                cursor += timedelta(days=1)
                price = close_price
                index += 1
            return rows

        start = start_date.strftime("%Y%m%d")
        end = end_date.strftime("%Y%m%d")
        frame, upstream = self._attempt(
            "daily",
            symbol=symbol,
            start=start,
            end=end,
            accept=lambda data: data is not None and not data.empty,
        )
        if frame is None or frame.empty:
            return []
        columns = list(frame.columns)
        date_col = self._column_or_raise(columns, DAILY_COLUMNS, "trade_date", upstream)
        open_col = self._column_or_raise(columns, DAILY_COLUMNS, "open", upstream)
        high_col = self._column_or_raise(columns, DAILY_COLUMNS, "high", upstream)
        low_col = self._column_or_raise(columns, DAILY_COLUMNS, "low", upstream)
        close_col = self._column_or_raise(columns, DAILY_COLUMNS, "close", upstream)
        volume_col = self._column_or_raise(columns, DAILY_COLUMNS, "volume", upstream)
        amount_col = self._column_or_raise(columns, DAILY_COLUMNS, "amount", upstream)
        limit_up_col = _find_column(columns, {"limit_up_price": ("涨停价", "limit_up_price", "upper_limit")}, "limit_up_price")
        limit_down_col = _find_column(columns, {"limit_down_price": ("跌停价", "limit_down_price", "lower_limit")}, "limit_down_price")
        suspension_col = _find_column(columns, {"is_suspended": ("是否停牌", "停牌状态", "is_suspended", "suspended")}, "is_suspended")
        has_limit_rule = bool(limit_up_col and limit_down_col)
        rows: list[dict] = []
        for _, row in frame.iterrows():
            trade_date = _to_date(row[date_col])
            if trade_date is None:
                continue
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": trade_date,
                    "open": _to_float(row[open_col]),
                    "high": _to_float(row[high_col]),
                    "low": _to_float(row[low_col]),
                    "close": _to_float(row[close_col]),
                    "volume": _to_float(row[volume_col]),
                    "amount": _to_float(row[amount_col]),
                    "is_suspended": _to_optional_bool(row[suspension_col]) if suspension_col else None,
                    "limit_up_price": _to_float(row[limit_up_col]) if limit_up_col else None,
                    "limit_down_price": _to_float(row[limit_down_col]) if limit_down_col else None,
                    "limit_rule_source": upstream if has_limit_rule else "unknown",
                    "limit_rule_version": "upstream_band_fields_v1" if has_limit_rule else "unknown",
                }
            )
        return rows

    def fetch_daily_bars_adjusted(self, symbol: str, start_date: date, end_date: date, adjust: str) -> list[dict]:
        """Fetch explicitly adjusted daily bars; never relabel raw stored prices."""
        if adjust not in {"qfq", "hfq"}:
            raise ValueError("adjust must be qfq or hfq")
        if self.mock_enabled:
            raise RuntimeError("模拟行情不提供真实复权因子，无法计算前复权/后复权。")
        if self._ak is None:
            raise RuntimeError(self._missing_dependency_message())

        start = start_date.strftime("%Y%m%d")
        end = end_date.strftime("%Y%m%d")
        failures: list[str] = []
        endpoints = (
            ("stock_zh_a_hist_em", lambda fn: fn(symbol=symbol, period="daily", start_date=start, end_date=end, adjust=adjust)),
            ("stock_zh_a_hist_sina", lambda fn: fn(symbol=f"{market_prefix(symbol)}{symbol}", period="daily", start_date=start, end_date=end, adjust=adjust)),
            ("stock_zh_a_hist_tx", lambda fn: fn(symbol=f"{market_prefix(symbol)}{symbol}", start_date=start, end_date=end, adjust=adjust)),
        )
        frame = None
        upstream = ""
        for endpoint, invoke in endpoints:
            fn, resolved = _resolve(self._ak, endpoint)
            if fn is None:
                failures.append(f"{endpoint}: endpoint unavailable")
                continue
            try:
                candidate = invoke(fn)
                if candidate is None or candidate.empty:
                    raise ValueError("返回空数据")
                frame, upstream = candidate, resolved
                break
            except Exception as exc:
                failures.append(f"{endpoint}: {type(exc).__name__}: {exc}")
        if frame is None or frame.empty:
            raise RuntimeError(f"{adjust} 复权行情获取失败：" + "；".join(failures))

        columns = list(frame.columns)
        fields = {
            key: self._column_or_raise(columns, DAILY_COLUMNS, key, upstream)
            for key in ("trade_date", "open", "high", "low", "close", "volume", "amount")
        }
        rows: list[dict] = []
        for _, row in frame.iterrows():
            trade_date = _to_date(row[fields["trade_date"]])
            if trade_date is None:
                continue
            rows.append({
                "symbol": symbol, "trade_date": trade_date,
                "open": _to_float(row[fields["open"]]),
                "high": _to_float(row[fields["high"]]),
                "low": _to_float(row[fields["low"]]),
                "close": _to_float(row[fields["close"]]),
                "volume": _to_float(row[fields["volume"]]),
                "amount": _to_float(row[fields["amount"]]),
            })
        if not rows:
            raise RuntimeError(f"{upstream} 未返回可用的 {adjust} 复权K线。")
        self._upstream_usage[f"daily_{adjust}"] = upstream
        return rows

    def fetch_minute_bars(self, symbol: str, start_time: datetime, end_time: datetime) -> list[dict]:
        if self.mock_enabled:
            rows = []
            cursor = start_time.replace(second=0, microsecond=0)
            base_price = 10.0 + (int(symbol[-2:]) / 100)
            index = 0
            while cursor <= end_time:
                open_price = round(base_price + index * 0.01, 2)
                close_price = round(open_price + 0.01, 2)
                rows.append(
                    {
                        "symbol": symbol,
                        "bar_time": cursor,
                        "open": open_price,
                        "high": round(close_price * 1.001, 2),
                        "low": round(open_price * 0.999, 2),
                        "close": close_price,
                        "volume": 1000.0,
                        "amount": close_price * 1000.0,
                    }
                )
                cursor += timedelta(minutes=1)
                index += 1
            return rows

        start = start_time.strftime("%Y-%m-%d %H:%M:%S")
        end = end_time.strftime("%Y-%m-%d %H:%M:%S")
        def covers_requested_range(data: Any) -> bool:
            if data is None or data.empty:
                return False
            time_column = _find_column(data.columns, MINUTE_COLUMNS, "bar_time")
            if time_column is None:
                return False
            for value in data[time_column].tolist():
                bar_time = _to_datetime(value)
                if bar_time is not None and start_time <= bar_time <= end_time:
                    return True
            return False

        frame, upstream = self._attempt(
            "minute",
            symbol=symbol,
            start=start,
            end=end,
            accept=covers_requested_range,
        )
        if frame is None or frame.empty:
            return []
        columns = list(frame.columns)
        time_col = self._column_or_raise(columns, MINUTE_COLUMNS, "bar_time", upstream)
        open_col = self._column_or_raise(columns, MINUTE_COLUMNS, "open", upstream)
        high_col = self._column_or_raise(columns, MINUTE_COLUMNS, "high", upstream)
        low_col = self._column_or_raise(columns, MINUTE_COLUMNS, "low", upstream)
        close_col = self._column_or_raise(columns, MINUTE_COLUMNS, "close", upstream)
        volume_col = self._column_or_raise(columns, MINUTE_COLUMNS, "volume", upstream)
        amount_col = _find_column(columns, MINUTE_COLUMNS, "amount")
        rows: list[dict] = []
        for _, row in frame.iterrows():
            bar_time = _to_datetime(row[time_col])
            if bar_time is None or not (start_time <= bar_time <= end_time):
                continue
            rows.append(
                {
                    "symbol": symbol,
                    "bar_time": bar_time,
                    "open": _to_float(row[open_col]),
                    "high": _to_float(row[high_col]),
                    "low": _to_float(row[low_col]),
                    "close": _to_float(row[close_col]),
                    "volume": _to_float(row[volume_col]),
                    "amount": _to_float(row[amount_col]) if amount_col else 0.0,
                }
            )
        return rows

    def fetch_realtime_quotes(self, symbols: list[str]) -> list[dict]:
        now = utcnow().replace(microsecond=0)
        if self.mock_enabled:
            target_symbols = symbols or ["000001", "600000", "600519"]
            quotes = []
            for symbol in target_symbols:
                seed = _symbol_seed(symbol)
                price = round(8.0 + (seed % 2000) / 100.0, 2)
                change_pct = round(((seed % 1201) / 100.0) - 6.0, 2)
                volume = 20000.0 + (seed % 500) * 350.0
                quotes.append(
                    {
                        "symbol": symbol,
                        "quote_time": now,
                        "price": price,
                        "change_pct": change_pct,
                        "volume": volume,
                        "amount": round(price * volume, 2),
                    }
                )
            return quotes

        frame, upstream = self._attempt("realtime")
        if frame is None or frame.empty:
            raise RuntimeError(f"{upstream} 未返回实时行情。")
        columns = list(frame.columns)
        symbol_col = self._column_or_raise(columns, SPOT_COLUMNS, "symbol", upstream)
        price_col = self._column_or_raise(columns, SPOT_COLUMNS, "price", upstream)
        change_col = _find_column(columns, SPOT_COLUMNS, "change_pct")
        volume_col = _find_column(columns, SPOT_COLUMNS, "volume")
        amount_col = _find_column(columns, SPOT_COLUMNS, "amount")
        wanted = {item.strip().zfill(6) for item in symbols if item.strip()}
        limit = max(1, settings.market_data_realtime_limit)
        quotes: list[dict] = []
        for _, row in frame.iterrows():
            symbol = self._symbol_text(row, symbol_col)
            if not symbol:
                continue
            if wanted and symbol not in wanted:
                continue
            price = _to_float(row[price_col])
            if price <= 0:
                continue
            quotes.append(
                {
                    "symbol": symbol,
                    "quote_time": now,
                    "price": price,
                    "change_pct": _to_float(row[change_col]) if change_col else 0.0,
                    "volume": _to_float(row[volume_col]) if volume_col else 0.0,
                    "amount": _to_float(row[amount_col]) if amount_col else 0.0,
                }
            )
            if not wanted and len(quotes) >= limit:
                break
        if wanted and not quotes:
            raise RuntimeError(
                f"{upstream} 实时行情快照中没有找到请求的证券：{sorted(wanted)}。"
            )
        return quotes

    def fetch_market_overview(self) -> dict[str, Any]:
        """Fetch a source-labelled snapshot for the home-page market overview."""
        captured_at = utcnow().isoformat()
        empty = {
            "available": False, "items": [], "source": "",
            "captured_at": captured_at, "notice": "当前行情数据暂不可用。",
        }
        result: dict[str, Any] = {
            "captured_at": captured_at,
            "provider": self.provider_name,
            "ashares": {
                "available": False, "total": 0, "up": 0, "down": 0,
                "flat": 0, "amount": None, "source": "",
                "captured_at": captured_at,
                "notice": "当前为模拟行情模式，不展示虚构的全市场涨跌家数。",
            },
            "global_indices": dict(empty),
            "precious_metals": dict(empty),
        }
        if self.mock_enabled:
            return _attach_market_quality(result)
        if self._ak is None:
            message = self._missing_dependency_message()
            for key in ("ashares", "global_indices", "precious_metals"):
                result[key]["notice"] = message
            return _attach_market_quality(result)

        # A-share breadth: use the complete Eastmoney spot snapshot, not the
        # small subset of symbols stored in the user's watchlist.
        breadth_failures: list[str] = []
        breadth_frame = None
        breadth_source = ""
        for source_name, fetcher in (("东方财富", _spot_eastmoney), ("新浪", _spot_sina)):
            try:
                candidate = fetcher(self._ak)
                if candidate is None or candidate.empty:
                    raise RuntimeError("返回空数据")
                columns = list(candidate.columns)
                change_col = _find_column(columns, SPOT_COLUMNS, "change_pct")
                if change_col is None:
                    raise RuntimeError("缺少涨跌幅字段")
                valid_changes = [
                    _to_float(value) for value in candidate[change_col].tolist()
                    if value is not None and str(value).strip() not in {"", "-", "nan", "None"}
                ]
                if not valid_changes:
                    raise RuntimeError("没有有效涨跌幅记录")
                breadth_frame, breadth_source = candidate, source_name
                break
            except Exception as exc:
                breadth_failures.append(f"{source_name}：{type(exc).__name__}: {exc}")
                logger.warning("Market breadth source %s failed: %s", source_name, exc)
        if breadth_frame is not None:
            columns = list(breadth_frame.columns)
            change_col = self._column_or_raise(columns, SPOT_COLUMNS, "change_pct", breadth_source)
            amount_col = _find_column(columns, SPOT_COLUMNS, "amount")
            changes = [
                _to_float(value) for value in breadth_frame[change_col].tolist()
                if value is not None and str(value).strip() not in {"", "-", "nan", "None"}
            ]
            result["ashares"] = {
                "available": True,
                "total": len(changes),
                "up": sum(value > 0 for value in changes),
                "down": sum(value < 0 for value in changes),
                "flat": sum(value == 0 for value in changes),
                "amount": sum(_to_float(value) for value in breadth_frame[amount_col].tolist()) if amount_col else None,
                "source": f"{breadth_source}全市场快照",
                "captured_at": captured_at,
                "notice": "按最新有效涨跌幅统计；不同数据源的证券覆盖范围可能略有差异。",
            }
        else:
            result["ashares"]["notice"] = "A股全市场涨跌统计获取失败：" + "；".join(breadth_failures)

        # Global benchmark indices: Eastmoney spot is primary. When it is
        # unavailable, use Sina daily closes as an explicitly labelled fallback
        # (never present a daily close as a live quote).
        global_failures: list[str] = []
        global_items: list[dict[str, Any]] = []
        global_source = ""
        try:
            fn, endpoint = _resolve(self._ak, "index_global_spot_em")
            if fn is None:
                raise RuntimeError("AkShare 未提供全球指数实时行情接口")
            frame = fn()
            if frame is None or frame.empty:
                raise RuntimeError("全球指数快照为空")
            name_col = next((name for name in ("名称", "name") if name in frame.columns), None)
            price_col = next((name for name in ("最新价", "最新", "price") if name in frame.columns), None)
            change_col = next((name for name in ("涨跌幅", "change_pct") if name in frame.columns), None)
            time_col = next((name for name in ("最新行情时间", "行情时间", "time") if name in frame.columns), None)
            if not name_col or not price_col or not change_col:
                raise RuntimeError("全球指数返回字段不完整")
            benchmarks = [
                ("标普500", ("标普500", "S&P 500", "SPX")),
                ("纳斯达克", ("纳斯达克", "NASDAQ", "纳指")),
                ("道琼斯", ("道琼斯", "DOW JONES", "道指")),
                ("日经225", ("日经225", "日经平均")),
                ("恒生指数", ("恒生指数", "恒生")),
            ]
            for label, aliases in benchmarks:
                matched = frame[frame[name_col].astype(str).str.contains("|".join(aliases), case=False, regex=True)]
                if matched.empty:
                    continue
                row = matched.iloc[0]
                price = _to_float(row[price_col])
                if price <= 0:
                    continue
                global_items.append({
                    "name": label, "price": price,
                    "change_pct": _to_float(row[change_col]), "unit": "点",
                    "time": str(row[time_col]) if time_col else "", "quote_type": "realtime",
                })
            if not global_items:
                raise RuntimeError("全球指数接口已响应，但未匹配到有效主要指数")
            global_source = endpoint or "东方财富全球指数"
        except Exception as exc:
            global_failures.append(f"东方财富：{type(exc).__name__}: {exc}")
            logger.warning("Global index primary source failed: %s", exc)

        if not global_items:
            sina_symbols = [
                ("标普500", ".INX"), ("纳斯达克", ".IXIC"), ("道琼斯", ".DJI")
            ]
            for label, symbol in sina_symbols:
                try:
                    fn, endpoint = _resolve(self._ak, "index_us_stock_sina")
                    if fn is None:
                        raise RuntimeError("AkShare 未提供新浪美股指数历史接口")
                    frame = fn(symbol=symbol)
                    if frame is None or frame.empty or "close" not in frame.columns:
                        raise RuntimeError("新浪未返回有效收盘价")
                    valid = frame.dropna(subset=["close"])
                    if len(valid) < 2:
                        raise RuntimeError("新浪历史数据不足两个交易日，无法计算涨跌幅")
                    latest, previous = valid.iloc[-1], valid.iloc[-2]
                    close = _to_float(latest["close"])
                    previous_close = _to_float(previous["close"])
                    if close <= 0 or previous_close <= 0:
                        raise RuntimeError("新浪收盘价无效")
                    trade_date = str(latest.get("date", ""))
                    global_items.append({
                        "name": label, "price": close,
                        "change_pct": (close / previous_close - 1) * 100,
                        "unit": "点", "time": trade_date, "quote_type": "daily_close",
                    })
                except Exception as exc:
                    global_failures.append(f"新浪 {symbol}：{type(exc).__name__}: {exc}")
            if global_items:
                global_source = "新浪历史日线（备用，非实时）"

        result["global_indices"] = {
            "available": bool(global_items), "items": global_items,
            "source": global_source, "captured_at": captured_at,
            "notice": (
                "备用数据为最近一个有效交易日收盘价，涨跌幅按相邻交易日收盘价计算，不代表盘中实时涨跌。"
                if global_source.startswith("新浪历史日线")
                else "" if global_items
                else "全球指数获取失败：" + "；".join(global_failures)
            ),
        }

        # COMEX gold/silver: Eastmoney first, Sina foreign-futures realtime
        # as fallback. Preserve each contract's own quote timestamp.
        metal_items: list[dict[str, Any]] = []
        metal_source = ""
        metal_failures: list[str] = []
        try:
            fn, endpoint = _resolve(self._ak, "futures_global_realtime_em", "futures_global_spot_em")
            if fn is None:
                raise RuntimeError("AkShare 未提供东方财富国际期货实时行情接口")
            frame = fn()
            if frame is None or frame.empty:
                raise RuntimeError("国际期货快照为空")
            name_col = next((name for name in ("名称", "name") if name in frame.columns), None)
            price_col = next((name for name in ("最新价", "price") if name in frame.columns), None)
            change_col = next((name for name in ("涨跌幅", "change_pct") if name in frame.columns), None)
            if not name_col or not price_col or not change_col:
                raise RuntimeError("国际期货行情返回字段不完整")
            for label, pattern in (("黄金（COMEX）", "COMEX黄金|COMEX黄金主力|黄金"), ("白银（COMEX）", "COMEX白银|COMEX白银主力|白银")):
                matched = frame[frame[name_col].astype(str).str.contains(pattern, case=False, regex=True)]
                if matched.empty:
                    continue
                row = matched.iloc[0]
                price = _to_float(row[price_col])
                if price <= 0:
                    continue
                metal_items.append({
                    "name": label, "price": price,
                    "change_pct": _to_float(row[change_col]), "unit": "美元/盎司",
                    "time": str(row.get("行情时间", "")), "quote_type": "realtime",
                })
            if not metal_items:
                raise RuntimeError("东方财富接口未匹配到有效黄金或白银合约")
            metal_source = endpoint or "东方财富国际期货"
        except Exception as exc:
            metal_failures.append(f"东方财富：{type(exc).__name__}: {exc}")
            logger.warning("Precious metals primary source failed: %s", exc)

        if not metal_items:
            try:
                fn, endpoint = _resolve(self._ak, "futures_foreign_realtime_sina", "futures_foreign_commodity_realtime")
                if fn is None:
                    raise RuntimeError("AkShare 未提供新浪外盘商品实时行情接口")
                frame = fn(symbol="GC,SI")
                if frame is None or frame.empty:
                    raise RuntimeError("新浪外盘贵金属快照为空")
                name_col = next((name for name in ("名称", "name") if name in frame.columns), None)
                price_col = next((name for name in ("最新价", "price") if name in frame.columns), None)
                change_col = next((name for name in ("涨跌幅", "change_pct") if name in frame.columns), None)
                if not name_col or not price_col or not change_col:
                    raise RuntimeError("新浪外盘行情返回字段不完整")
                for label, pattern in (("黄金（COMEX）", "COMEX黄金|黄金"), ("白银（COMEX）", "COMEX白银|白银")):
                    matched = frame[frame[name_col].astype(str).str.contains(pattern, case=False, regex=True)]
                    if matched.empty:
                        continue
                    row = matched.iloc[0]
                    price = _to_float(row[price_col])
                    if price <= 0:
                        continue
                    quote_time = " ".join(
                        str(row.get(key, "")).strip() for key in ("日期", "行情时间")
                        if str(row.get(key, "")).strip()
                    )
                    metal_items.append({
                        "name": label, "price": price,
                        "change_pct": _to_float(row[change_col]), "unit": "美元/盎司",
                        "time": quote_time, "quote_type": "realtime",
                    })
                if not metal_items:
                    raise RuntimeError("新浪接口未匹配到有效COMEX黄金或白银")
                metal_source = endpoint or "新浪外盘期货实时行情"
            except Exception as exc:
                metal_failures.append(f"新浪：{type(exc).__name__}: {exc}")

        result["precious_metals"] = {
            "available": bool(metal_items), "items": metal_items,
            "source": metal_source, "captured_at": captured_at,
            "notice": "" if metal_items else "贵金属行情获取失败：" + "；".join(metal_failures),
        }

        return _attach_market_quality(result)

