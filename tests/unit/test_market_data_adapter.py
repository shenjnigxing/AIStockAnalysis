"""Market data adapter tests.

The adapter is the only module that talks to AkShare, so it is exercised
against a fake AkShare module. Endpoint renames, upstream fallbacks and the
column differences between upstreams are covered here without touching the
network.
"""

from __future__ import annotations

import sys
import types
from datetime import date, datetime

import pandas as pd
import pytest

from data_ingest.market_data import (
    UPSTREAMS,
    UPSTREAM_PRIORITY,
    AkshareMarketDataAdapter,
    _resolve,
    _to_optional_bool,
    market_prefix,
)
from stock_config.settings import settings


@pytest.fixture
def real_provider() -> None:
    """Force the real (non mock) provider for the duration of a test."""
    original_provider = settings.market_data_provider
    original_interval = settings.market_data_request_interval
    object.__setattr__(settings, "market_data_provider", "akshare")
    object.__setattr__(settings, "market_data_request_interval", 0.0)
    try:
        yield
    finally:
        object.__setattr__(settings, "market_data_provider", original_provider)
        object.__setattr__(settings, "market_data_request_interval", original_interval)


def _fake_akshare(**attributes) -> types.ModuleType:
    module = types.ModuleType("akshare")
    for name, value in attributes.items():
        setattr(module, name, value)
    return module


def _adapter(monkeypatch: pytest.MonkeyPatch, module: types.ModuleType) -> AkshareMarketDataAdapter:
    monkeypatch.setitem(sys.modules, "akshare", module)
    return AkshareMarketDataAdapter()


def _em_daily_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "日期": "2024-01-02",
                "开盘": 10.0,
                "收盘": 10.5,
                "最高": 11.0,
                "最低": 9.5,
                "成交量": 1000.0,
                "成交额": 10500.0,
                "涨停价": 11.55,
                "跌停价": 9.45,
                "是否停牌": "否",
            },
            {
                "日期": "2024-01-03",
                "开盘": 10.5,
                "收盘": 10.2,
                "最高": 10.8,
                "最低": 10.1,
                "成交量": 1200.0,
                "成交额": 12240.0,
                "涨停价": 11.55,
                "跌停价": 9.45,
                "是否停牌": "否",
            },
        ]
    )


def _sina_daily_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "date": "2024-01-02",
                "open": 20.0,
                "high": 21.0,
                "low": 19.5,
                "close": 20.5,
                "volume": 2000.0,
                "amount": 41000.0,
            }
        ]
    )


def _em_spot_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "代码": "600000",
                "名称": "浦发银行",
                "最新价": 9.5,
                "涨跌幅": 1.2,
                "成交量": 500.0,
                "成交额": 4750.0,
            }
        ]
    )


# ----------------------------------------------------------------------
# endpoint resolution
# ----------------------------------------------------------------------
def test_resolve_prefers_the_modern_endpoint_name() -> None:
    module = _fake_akshare(stock_zh_a_hist_em=lambda **_: None, stock_zh_a_hist=lambda **_: None)
    function, name = _resolve(module, "stock_zh_a_hist_em", "stock_zh_a_hist")
    assert function is not None
    assert name == "stock_zh_a_hist_em"


def test_resolve_falls_back_to_the_legacy_endpoint_name() -> None:
    """AkShare renamed stock_zh_a_hist; older installs still expose it."""
    module = _fake_akshare(stock_zh_a_hist=lambda **_: None)
    function, name = _resolve(module, "stock_zh_a_hist_em", "stock_zh_a_hist")
    assert function is not None
    assert name == "stock_zh_a_hist"


def test_resolve_reports_a_missing_endpoint() -> None:
    module = _fake_akshare()
    function, name = _resolve(module, "calendar_trade_date_hist_sina")
    assert function is None
    assert name == ""


# ----------------------------------------------------------------------
# upstream fallback
# ----------------------------------------------------------------------
def test_daily_bars_use_the_first_upstream_that_answers(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    def boom(**_: object) -> pd.DataFrame:
        raise RuntimeError("push2 rate limit")

    module = _fake_akshare(
        stock_zh_a_hist_em=boom,
        stock_zh_a_hist_sina=lambda **_: _sina_daily_frame(),
    )
    adapter = _adapter(monkeypatch, module)
    rows = adapter.fetch_daily_bars("000001", date(2024, 1, 1), date(2024, 1, 5))
    assert len(rows) == 1
    assert rows[0]["close"] == 20.5
    assert rows[0]["trade_date"] == date(2024, 1, 2)
    assert adapter.upstream_usage["daily"] == "sina"


def test_daily_bars_normalise_the_eastmoney_columns(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    module = _fake_akshare(stock_zh_a_hist_em=lambda **_: _em_daily_frame())
    adapter = _adapter(monkeypatch, module)
    rows = adapter.fetch_daily_bars("000001", date(2024, 1, 1), date(2024, 1, 5))
    assert len(rows) == 2
    assert rows[0]["open"] == 10.0
    assert rows[0]["high"] == 11.0
    assert rows[0]["trade_date"] == date(2024, 1, 2)
    assert adapter.upstream_usage["daily"] == "eastmoney"
    assert rows[0]["limit_up_price"] == pytest.approx(11.55)
    assert rows[0]["limit_down_price"] == pytest.approx(9.45)
    assert rows[0]["is_suspended"] is False
    assert rows[0]["limit_rule_source"] == "eastmoney"
    assert rows[0]["limit_rule_version"] == "upstream_band_fields_v1"


def test_daily_bars_without_constraint_metadata_remain_unverified(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    module = _fake_akshare(stock_zh_a_hist_sina=lambda **_: _sina_daily_frame())
    rows = _adapter(monkeypatch, module).fetch_daily_bars("000001", date(2024, 1, 1), date(2024, 1, 5))
    assert rows[0]["is_suspended"] is None
    assert rows[0]["limit_up_price"] is None
    assert rows[0]["limit_down_price"] is None
    assert rows[0]["limit_rule_source"] == "unknown"


def test_suspension_flag_parser_preserves_unknown_values() -> None:
    assert _to_optional_bool("停牌") is True
    assert _to_optional_bool("正常") is False
    assert _to_optional_bool("未确认") is None
    assert _to_optional_bool(None) is None


def test_every_upstream_failing_raises_with_diagnostics(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    def boom(**_: object) -> pd.DataFrame:
        raise RuntimeError("blocked")

    module = _fake_akshare(
        stock_zh_a_hist_em=boom,
        stock_zh_a_hist_sina=boom,
        stock_zh_a_hist_tx=boom,
    )
    adapter = _adapter(monkeypatch, module)
    with pytest.raises(RuntimeError) as excinfo:
        adapter.fetch_daily_bars("000001", date(2024, 1, 1), date(2024, 1, 5))
    message = str(excinfo.value)
    assert "eastmoney" in message
    assert "sina" in message
    assert "tencent" in message


def test_the_adapter_never_falls_back_to_mock_prices(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    module = _fake_akshare()
    adapter = _adapter(monkeypatch, module)
    with pytest.raises(RuntimeError) as excinfo:
        adapter.fetch_daily_bars("000001", date(2024, 1, 1), date(2024, 1, 5))
    assert "mock" not in str(excinfo.value).lower()


# ----------------------------------------------------------------------
# symbol handling
# ----------------------------------------------------------------------
def test_market_prefix_maps_the_exchange() -> None:
    assert market_prefix("000001") == "sz"
    assert market_prefix("600519") == "sh"
    assert market_prefix("300750") == "sz"
    assert market_prefix("830799") == "bj"


def test_master_strips_the_sina_market_prefix(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    frame = pd.DataFrame(
        [{"代码": "sh600000", "名称": "浦发银行", "最新价": 9.5, "涨跌幅": 1.0, "成交量": 1.0, "成交额": 1.0}]
    )

    def boom(**_: object) -> pd.DataFrame:
        raise RuntimeError("blocked")

    module = _fake_akshare(stock_zh_a_spot_em=boom, stock_zh_a_spot_sina=lambda **_: frame)
    adapter = _adapter(monkeypatch, module)
    rows = adapter.fetch_stock_master()
    assert rows[0]["symbol"] == "600000"
    assert rows[0]["market"] == "SH"


def test_realtime_quotes_fail_when_the_symbol_is_missing(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    module = _fake_akshare(stock_zh_a_spot_em=lambda **_: _em_spot_frame())
    adapter = _adapter(monkeypatch, module)
    with pytest.raises(RuntimeError):
        adapter.fetch_realtime_quotes(["000001"])


def test_sina_minute_bars_are_normalised_and_range_filtered(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    frame = pd.DataFrame(
        [
            {"day": "2026-12-18 09:30:00", "open": 10.0, "high": 10.5, "low": 9.8, "close": 10.2, "volume": 100.0, "amount": 1020.0},
            {"day": "2026-12-18 09:31:00", "open": 10.2, "high": 10.6, "low": 10.1, "close": 10.4, "volume": 120.0, "amount": 1248.0},
            {"day": "2026-12-18 09:32:00", "open": 10.4, "high": 10.7, "low": 10.3, "close": 10.5, "volume": 130.0, "amount": 1365.0},
        ]
    )
    calls: list[tuple[str, str, str]] = []

    def sina(symbol: str, period: str, adjust: str) -> pd.DataFrame:
        calls.append((symbol, period, adjust))
        return frame

    adapter = _adapter(monkeypatch, _fake_akshare(stock_zh_a_hist_min_sina=sina))
    rows = adapter.fetch_minute_bars(
        "600519",
        datetime(2026, 12, 18, 9, 31),
        datetime(2026, 12, 18, 9, 32),
    )
    assert calls == [("sh600519", "1", "")]
    assert len(rows) == 2
    assert rows[0]["bar_time"] == datetime(2026, 12, 18, 9, 31)
    assert rows[0]["close"] == 10.4
    assert rows[1]["amount"] == 1365.0
    assert adapter.upstream_usage["minute"] == "sina"


def test_sina_minute_data_outside_requested_range_falls_back_to_eastmoney(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    sina_frame = pd.DataFrame(
        [{"day": "2026-12-17 09:30:00", "open": 10.0, "high": 10.5, "low": 9.8, "close": 10.2, "volume": 100.0, "amount": 1020.0}]
    )
    eastmoney_frame = pd.DataFrame(
        [{"时间": "2026-12-18 09:30:00", "开盘": 11.0, "最高": 11.5, "最低": 10.8, "收盘": 11.2, "成交量": 200.0, "成交额": 2240.0}]
    )
    module = _fake_akshare(
        stock_zh_a_hist_min_sina=lambda **_: sina_frame,
        stock_zh_a_hist_min_em=lambda **_: eastmoney_frame,
    )
    adapter = _adapter(monkeypatch, module)
    rows = adapter.fetch_minute_bars(
        "600519",
        datetime(2026, 12, 18, 9, 30),
        datetime(2026, 12, 18, 9, 30),
    )
    assert len(rows) == 1
    assert rows[0]["close"] == 11.2
    assert adapter.upstream_usage["minute"] == "eastmoney"


def test_upstream_priority_is_configured_per_market_data_kind() -> None:
    assert [item.name for item in UPSTREAMS] == ["eastmoney", "sina", "tencent"]
    assert UPSTREAM_PRIORITY["realtime"] == ("eastmoney", "sina")
    assert UPSTREAM_PRIORITY["daily"] == ("sina", "tencent", "eastmoney")
    assert UPSTREAM_PRIORITY["minute"] == ("eastmoney", "sina")


def test_adjusted_daily_bars_request_qfq_from_the_upstream(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    calls: list[tuple[str, str]] = []

    def eastmoney(symbol: str, period: str, start_date: str, end_date: str, adjust: str) -> pd.DataFrame:
        calls.append((symbol, adjust))
        return _em_daily_frame()

    adapter = _adapter(monkeypatch, _fake_akshare(stock_zh_a_hist_em=eastmoney))
    rows = adapter.fetch_daily_bars_adjusted("600519", date(2024, 1, 1), date(2024, 1, 5), "qfq")
    assert len(rows) == 2
    assert calls == [("600519", "qfq")]
    assert adapter.upstream_usage["daily_qfq"] == "stock_zh_a_hist_em"


def test_adjusted_daily_bars_reject_unsupported_adjustment(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    adapter = _adapter(monkeypatch, _fake_akshare())
    with pytest.raises(ValueError, match="qfq or hfq"):
        adapter.fetch_daily_bars_adjusted("600519", date(2024, 1, 1), date(2024, 1, 5), "raw")

def test_market_overview_counts_full_market_and_selects_global_quotes(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    global_frame = pd.DataFrame([
        {"名称": "标普500", "最新价": 6000.0, "涨跌幅": 0.5, "最新行情时间": "2026-12-18 09:30:00"},
        {"名称": "纳斯达克综合指数", "最新价": 20000.0, "涨跌幅": -0.2, "最新行情时间": "2026-12-18 09:30:00"},
    ])
    metals_frame = pd.DataFrame([
        {"名称": "COMEX黄金", "最新价": 4300.0, "涨跌幅": 0.8},
        {"名称": "COMEX白银", "最新价": 65.0, "涨跌幅": -0.1},
    ])
    module = _fake_akshare(
        stock_zh_a_spot_em=lambda: _em_spot_frame(),
        index_global_spot_em=lambda: global_frame,
        futures_global_realtime_em=lambda: metals_frame,
    )
    overview = _adapter(monkeypatch, module).fetch_market_overview()
    assert overview["ashares"]["available"] is True
    assert overview["ashares"]["up"] == 1
    assert overview["ashares"]["down"] == 0
    assert overview["global_indices"]["items"][0]["name"] == "标普500"
    assert overview["precious_metals"]["items"][0]["unit"] == "美元/盎司"


def test_mock_market_overview_does_not_invent_market_breadth(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    original_provider = settings.market_data_provider
    object.__setattr__(settings, "market_data_provider", "mock")
    try:
        overview = _adapter(monkeypatch, _fake_akshare()).fetch_market_overview()
    finally:
        object.__setattr__(settings, "market_data_provider", original_provider)
    assert overview["ashares"]["available"] is False
    assert overview["ashares"]["total"] == 0
    assert "不展示虚构" in overview["ashares"]["notice"]




def test_market_overview_falls_back_to_sina_for_a_share_breadth(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    def blocked() -> pd.DataFrame:
        raise RuntimeError("Eastmoney rate limited")

    sina_frame = pd.DataFrame([
        {"代码": "sh600000", "名称": "浦发银行", "最新价": 9.5, "涨跌幅": 1.2, "成交量": 500.0, "成交额": 4750.0},
        {"代码": "sz000001", "名称": "平安银行", "最新价": 10.0, "涨跌幅": -0.8, "成交量": 600.0, "成交额": 6000.0},
        {"代码": "sz000002", "名称": "万科A", "最新价": 8.0, "涨跌幅": 0.0, "成交量": 700.0, "成交额": 5600.0},
    ])
    module = _fake_akshare(
        stock_zh_a_spot_em=blocked,
        stock_zh_a_spot_sina=lambda: sina_frame,
    )
    overview = _adapter(monkeypatch, module).fetch_market_overview()
    assert overview["ashares"]["available"] is True
    assert overview["ashares"]["source"] == "新浪全市场快照"
    assert overview["ashares"]["total"] == 3
    assert overview["ashares"]["up"] == 1
    assert overview["ashares"]["down"] == 1
    assert overview["ashares"]["flat"] == 1


def test_adjusted_daily_bars_fall_back_to_tencent(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    def blocked(**_: object) -> pd.DataFrame:
        raise RuntimeError("upstream unavailable")

    calls: list[tuple[str, str]] = []

    def tencent(symbol: str, start_date: str, end_date: str, adjust: str) -> pd.DataFrame:
        calls.append((symbol, adjust))
        return _sina_daily_frame()

    adapter = _adapter(
        monkeypatch,
        _fake_akshare(
            stock_zh_a_hist_em=blocked,
            stock_zh_a_hist_sina=blocked,
            stock_zh_a_hist_tx=tencent,
        ),
    )
    rows = adapter.fetch_daily_bars_adjusted(
        "600519", date(2024, 1, 1), date(2024, 1, 5), "qfq"
    )
    assert len(rows) == 1
    assert calls == [("sh600519", "qfq")]
    assert adapter.upstream_usage["daily_qfq"] == "stock_zh_a_hist_tx"



def test_global_indices_fall_back_to_sina_daily_closes(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    def blocked() -> pd.DataFrame:
        raise RuntimeError("Eastmoney unavailable")

    def sina(symbol: str) -> pd.DataFrame:
        return pd.DataFrame([
            {"date": "2026-12-17", "close": 100.0},
            {"date": "2026-12-18", "close": 102.0},
        ])

    module = _fake_akshare(
        stock_zh_a_spot_em=lambda: _em_spot_frame(),
        index_global_spot_em=blocked,
        index_us_stock_sina=sina,
        futures_global_realtime_em=lambda: pd.DataFrame([
            {"名称": "COMEX黄金", "最新价": 4300.0, "涨跌幅": 0.8}
        ]),
    )
    overview = _adapter(monkeypatch, module).fetch_market_overview()
    assert overview["global_indices"]["available"] is True
    assert overview["global_indices"]["source"] == "新浪历史日线（备用，非实时）"
    assert overview["global_indices"]["items"][0]["change_pct"] == pytest.approx(2.0)
    assert overview["global_indices"]["items"][0]["quote_type"] == "daily_close"
    assert "不代表盘中实时涨跌" in overview["global_indices"]["notice"]


def test_precious_metals_fall_back_to_sina_realtime(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    def blocked() -> pd.DataFrame:
        raise RuntimeError("Eastmoney unavailable")

    sina_frame = pd.DataFrame([
        {"名称": "COMEX黄金", "最新价": 4300.0, "涨跌幅": 0.8, "日期": "2026-12-18", "行情时间": "10:30:00"},
        {"名称": "COMEX白银", "最新价": 65.0, "涨跌幅": -0.1, "日期": "2026-12-18", "行情时间": "10:30:00"},
    ])
    calls: list[str] = []

    def sina(symbol: str) -> pd.DataFrame:
        calls.append(symbol)
        return sina_frame

    module = _fake_akshare(
        stock_zh_a_spot_em=lambda: _em_spot_frame(),
        index_global_spot_em=lambda: pd.DataFrame([
            {"名称": "标普500", "最新价": 6000.0, "涨跌幅": 0.5}
        ]),
        futures_global_realtime_em=blocked,
        futures_foreign_realtime_sina=sina,
    )
    overview = _adapter(monkeypatch, module).fetch_market_overview()
    assert calls == ["GC,SI"]
    assert overview["precious_metals"]["available"] is True
    assert overview["precious_metals"]["source"] == "futures_foreign_realtime_sina"
    assert overview["precious_metals"]["items"][0]["time"] == "2026-12-18 10:30:00"
    assert overview["precious_metals"]["items"][0]["quote_type"] == "realtime"


def test_market_overview_includes_source_level_quality_summary(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    module = _fake_akshare(
        stock_zh_a_spot_em=lambda: _em_spot_frame(),
        index_global_spot_em=lambda: pd.DataFrame([
            {"名称": "标普500", "最新价": 6000.0, "涨跌幅": 0.5},
            {"名称": "纳斯达克综合指数", "最新价": 20000.0, "涨跌幅": 0.2},
            {"名称": "道琼斯工业平均指数", "最新价": 43000.0, "涨跌幅": 0.1},
            {"名称": "日经225", "最新价": 39000.0, "涨跌幅": -0.1},
            {"名称": "恒生指数", "最新价": 20000.0, "涨跌幅": 0.3}
        ]),
        futures_global_realtime_em=lambda: pd.DataFrame([
            {"名称": "COMEX黄金", "最新价": 4300.0, "涨跌幅": 0.8},
            {"名称": "COMEX白银", "最新价": 65.0, "涨跌幅": -0.1}
        ]),
    )
    overview = _adapter(monkeypatch, module).fetch_market_overview()
    quality = overview["data_quality"]
    assert quality["status"] == "healthy"
    assert quality["available_markets"] == 3
    assert {item["key"] for item in quality["markets"]} == {"ashares", "global_indices", "precious_metals"}
    assert "不代表每条行情的实际成交时间" in quality["timestamp_semantics"]


def test_market_overview_marks_daily_close_fallback_as_degraded(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    def blocked() -> pd.DataFrame:
        raise RuntimeError("upstream unavailable")

    module = _fake_akshare(
        stock_zh_a_spot_em=lambda: _em_spot_frame(),
        index_global_spot_em=blocked,
        index_us_stock_sina=lambda symbol: pd.DataFrame([
            {"date": "2026-12-17", "close": 100.0},
            {"date": "2026-12-18", "close": 101.0},
        ]),
        futures_global_realtime_em=lambda: pd.DataFrame([
            {"名称": "COMEX黄金", "最新价": 4300.0, "涨跌幅": 0.8}
        ]),
    )
    overview = _adapter(monkeypatch, module).fetch_market_overview()
    quality = overview["data_quality"]
    assert quality["status"] == "degraded"
    global_health = next(item for item in quality["markets"] if item["key"] == "global_indices")
    assert global_health["state"] == "delayed"
    assert global_health["state_label"] == "历史收盘数据"


def test_market_overview_marks_missing_metal_contract_as_partial_coverage(
    monkeypatch: pytest.MonkeyPatch, real_provider: None
) -> None:
    module = _fake_akshare(
        stock_zh_a_spot_em=lambda: _em_spot_frame(),
        index_global_spot_em=lambda: pd.DataFrame([
            {"名称": "标普500", "最新价": 6000.0, "涨跌幅": 0.5},
            {"名称": "纳斯达克综合指数", "最新价": 20000.0, "涨跌幅": 0.2},
            {"名称": "道琼斯工业平均指数", "最新价": 43000.0, "涨跌幅": 0.1},
            {"名称": "日经225", "最新价": 39000.0, "涨跌幅": -0.1},
            {"名称": "恒生指数", "最新价": 20000.0, "涨跌幅": 0.3}
        ]),
        futures_global_realtime_em=lambda: pd.DataFrame([
            {"名称": "COMEX黄金", "最新价": 4300.0, "涨跌幅": 0.8}
        ]),
    )
    overview = _adapter(monkeypatch, module).fetch_market_overview()
    metal_health = next(item for item in overview["data_quality"]["markets"] if item["key"] == "precious_metals")
    assert overview["data_quality"]["status"] == "degraded"
    assert metal_health["state"] == "partial"
    assert metal_health["record_count"] == 1
    assert metal_health["expected_count"] == 2
