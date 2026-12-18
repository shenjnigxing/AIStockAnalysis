"""Market data adapter tests.

The adapter is the only module that talks to AkShare, so it is exercised
against a fake AkShare module. Endpoint renames, upstream fallbacks and the
column differences between upstreams are covered here without touching the
network.
"""

from __future__ import annotations

import sys
import types
from datetime import date

import pandas as pd
import pytest

from data_ingest.market_data import (
    UPSTREAMS,
    AkshareMarketDataAdapter,
    _resolve,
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
            },
            {
                "日期": "2024-01-03",
                "开盘": 10.5,
                "收盘": 10.2,
                "最高": 10.8,
                "最低": 10.1,
                "成交量": 1200.0,
                "成交额": 12240.0,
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


def test_the_upstream_order_is_stable() -> None:
    assert [item.name for item in UPSTREAMS] == ["eastmoney", "sina", "tencent"]
