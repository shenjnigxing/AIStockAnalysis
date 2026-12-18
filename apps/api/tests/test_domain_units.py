"""Unit tests for the domain rules.

These exercise the decision logic directly, without going through HTTP, so a
failure points at the rule rather than at the transport layer.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from stock_common.clock import MARKET_TIMEZONE, trading_day
from stock_common.errors import ConflictError
from stock_db.models import DailyBar, RealtimeQuote
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_db.session import SessionLocal
from paper_trading_core.paper_trading import PaperTradingService
from risk_core.risk import RiskService
from strategy_core.strategy_engine import StrategyRegistry
from recommendation_core.llm_explainer import MockLLMExplainer, get_llm_explainer


@pytest.fixture()
def uow() -> UnitOfWork:
    session = SessionLocal()
    work = UnitOfWork.for_session(session)
    yield work
    session.close()


# ----------------------------------------------------------------------
# risk engine
# ----------------------------------------------------------------------
def test_kill_switch_hard_rejects_every_order(uow: UnitOfWork) -> None:
    service = RiskService(uow)
    service.set_kill_switch(True, "test")
    result = service.evaluate_order("000001", "buy", 10.0, 100, recommendation_level="A")
    assert result["decision"] == "reject"
    assert "kill_switch_enabled" in result["hard_reject_rules"]


def test_insufficient_cash_is_rejected(uow: UnitOfWork) -> None:
    service = RiskService(uow)
    service.update_config({"max_single_order_amount": 10_000_000})
    result = service.evaluate_order("000001", "buy", 10.0, 200_000, recommendation_level="A")
    assert result["decision"] == "reject"
    assert "insufficient_cash" in result["hard_reject_rules"]


def test_low_recommendation_level_requires_manual_acknowledgement(uow: UnitOfWork) -> None:
    service = RiskService(uow)
    service.set_kill_switch(False, "test")
    service.update_config({"min_recommendation_level": "B"})
    blocked = service.evaluate_order("000001", "buy", 10.0, 100, recommendation_level="C")
    assert blocked["decision"] == "manual_review_required"
    assert "recommendation_level_low" in blocked["manual_review_rules"]
    assert blocked["requires_manual_ack"] is True

    acknowledged = service.evaluate_order(
        "000001", "buy", 10.0, 100, recommendation_level="C", manual_ack=True
    )
    assert acknowledged["decision"] != "manual_review_required"


def test_position_ratio_limit_rejects_an_oversized_buy(uow: UnitOfWork) -> None:
    service = RiskService(uow)
    service.set_kill_switch(False, "test")
    service.update_config({"max_single_order_amount": 10_000_000, "max_position_ratio": 0.01})
    result = service.evaluate_order("000001", "buy", 10.0, 50_000, recommendation_level="A")
    assert result["decision"] == "reject"
    assert "position_ratio_exceeded" in result["hard_reject_rules"]


def test_selling_more_than_the_position_is_rejected(uow: UnitOfWork) -> None:
    service = RiskService(uow)
    service.set_kill_switch(False, "test")
    result = service.evaluate_order("000001", "sell", 10.0, 100, recommendation_level="A")
    assert result["decision"] == "reject"
    assert "insufficient_position" in result["hard_reject_rules"]


def test_daily_counters_use_the_market_day_boundary(uow: UnitOfWork) -> None:
    service = RiskService(uow)
    boundary = service._market_day_start_utc()
    assert boundary.tzinfo is None
    local_start = datetime.combine(trading_day(), datetime.min.time(), tzinfo=MARKET_TIMEZONE)
    assert boundary == local_start.astimezone(tz=None).replace(tzinfo=None) or boundary.hour == 16


# ----------------------------------------------------------------------
# paper trading matching engine
# ----------------------------------------------------------------------
def _seed_quote(uow: UnitOfWork, symbol: str, price: float) -> None:
    uow.session.add(
        RealtimeQuote(
            symbol=symbol,
            quote_time=datetime(2026, 3, 17, 3, 0),
            price=price,
            change_pct=1.0,
            volume=10_000,
            amount=price * 10_000,
            source_provider="mock",
        )
    )
    uow.commit()


def test_limit_buy_below_the_market_price_does_not_fill(uow: UnitOfWork) -> None:
    _seed_quote(uow, "000001", 12.0)
    service = PaperTradingService(uow)
    order = service.place_order("000001", "buy", 10.0, 100, recommendation_level="A")
    assert order.status == "submitted"
    assert uow.paper_trades.recent() == []


def test_limit_buy_at_or_below_the_market_price_fills(uow: UnitOfWork) -> None:
    _seed_quote(uow, "000001", 10.0)
    service = PaperTradingService(uow)
    order = service.place_order("000001", "buy", 10.0, 100, recommendation_level="A")
    assert order.status == "filled"
    trades = uow.paper_trades.recent()
    assert len(trades) == 1
    assert trades[0].quantity == 100


def test_limit_sell_above_the_market_price_does_not_fill(uow: UnitOfWork) -> None:
    _seed_quote(uow, "000001", 10.0)
    service = PaperTradingService(uow)
    service.place_order("000001", "buy", 10.0, 100, recommendation_level="A")
    order = service.place_order("000001", "sell", 12.0, 100, recommendation_level="A")
    assert order.status != "filled"


def test_order_without_a_market_price_stays_pending(uow: UnitOfWork) -> None:
    service = PaperTradingService(uow)
    order = service.place_order("000001", "buy", 10.0, 100, recommendation_level="A")
    assert order.status == "submitted"
    assert uow.paper_trades.recent() == []


def test_buy_below_one_lot_is_not_matched(uow: UnitOfWork) -> None:
    _seed_quote(uow, "000001", 10.0)
    service = PaperTradingService(uow)
    order = service.place_order("000001", "buy", 10.0, 50, recommendation_level="A")
    assert order.status == "submitted"


def test_cash_and_position_stay_in_sync_after_a_fill(uow: UnitOfWork) -> None:
    _seed_quote(uow, "000001", 10.0)
    service = PaperTradingService(uow)
    service.place_order("000001", "buy", 10.0, 100, recommendation_level="A")
    account = uow.paper_accounts.default()
    position = uow.paper_positions.get(account.id, "000001")
    assert position.quantity == 100
    assert position.avg_price > 0
    assert account.cash < account.initial_cash
    assert account.total_assets == pytest.approx(account.cash + account.market_value, rel=1e-6)


# ----------------------------------------------------------------------
# backtest
# ----------------------------------------------------------------------
def test_execution_metadata_normalisation_preserves_unknowns_and_rejects_partial_bands() -> None:
    from data_ingest.data_sync import _normalise_execution_metadata

    absent, warned = _normalise_execution_metadata({"is_suspended": False})
    assert warned is False
    assert absent["is_suspended"] is False
    assert absent["limit_up_price"] is None
    assert absent["limit_down_price"] is None
    assert absent["limit_rule_source"] == "unknown"

    partial, warned = _normalise_execution_metadata({
        "is_suspended": False,
        "limit_up_price": 11.0,
        "limit_down_price": None,
        "limit_rule_source": "eastmoney",
        "limit_rule_version": "provider-v1",
    })
    assert warned is True
    assert partial["is_suspended"] is False
    assert partial["limit_up_price"] is None
    assert partial["limit_down_price"] is None
    assert partial["limit_rule_source"] == "unknown"

    valid, warned = _normalise_execution_metadata({
        "is_suspended": False,
        "limit_up_price": 11.0,
        "limit_down_price": 9.0,
        "limit_rule_source": "eastmoney",
        "limit_rule_version": "provider-v1",
    })
    assert warned is False
    assert valid["limit_up_price"] == pytest.approx(11.0)
    assert valid["limit_down_price"] == pytest.approx(9.0)


def test_a_share_execution_constraints_fail_closed() -> None:
    from types import SimpleNamespace

    from backtest_core.backtest import _execution_block_reason

    base = {
        "open": 10.0,
        "is_suspended": False,
        "limit_up_price": 11.0,
        "limit_down_price": 9.0,
        "limit_rule_source": "exchange-feed",
        "limit_rule_version": "provider-rule-v1",
    }
    known = SimpleNamespace(**base)
    assert _execution_block_reason(known, "buy", date(2026, 1, 2), None) is None
    assert _execution_block_reason(known, "sell", date(2026, 1, 2), date(2026, 1, 1)) is None

    suspended = SimpleNamespace(**{**base, "is_suspended": True})
    assert _execution_block_reason(suspended, "buy", date(2026, 1, 2), None) == "suspended"

    unknown_suspension = SimpleNamespace(**{**base, "is_suspended": None})
    assert _execution_block_reason(unknown_suspension, "buy", date(2026, 1, 2), None) == "suspension_status_unknown"

    unknown_limits = SimpleNamespace(**{**base, "limit_up_price": None, "limit_down_price": None, "limit_rule_source": "unknown", "limit_rule_version": "unknown"})
    assert _execution_block_reason(unknown_limits, "buy", date(2026, 1, 2), None) == "price_limit_rule_unknown"

    at_limit_up = SimpleNamespace(**{**base, "open": 11.0})
    assert _execution_block_reason(at_limit_up, "buy", date(2026, 1, 2), None) == "limit_up_unfillable"

    at_limit_down = SimpleNamespace(**{**base, "open": 9.0})
    assert _execution_block_reason(at_limit_down, "sell", date(2026, 1, 2), date(2026, 1, 1)) == "limit_down_unfillable"

    same_day_sell = SimpleNamespace(**base)
    assert _execution_block_reason(same_day_sell, "sell", date(2026, 1, 2), date(2026, 1, 2)) == "t_plus_1_not_sellable"


def test_market_impact_uses_trailing_liquidity_and_caps_participation() -> None:
    from backtest_core.backtest import _market_impact_rate

    rate, reason = _market_impact_rate(100_000, 10_000_000, 5, 0.1)
    assert reason is None
    assert rate == pytest.approx(0.00005)

    rate, reason = _market_impact_rate(2_000_000, 10_000_000, 5, 0.1)
    assert rate is None
    assert reason == "participation_limit_exceeded"

    rate, reason = _market_impact_rate(10_000, 0, 5, 0.1)
    assert rate is None
    assert reason == "liquidity_history_unknown"


def test_backtest_rejects_adjusted_or_unknown_price_basis(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService

    start = date(2026, 2, 1)
    for offset in range(21):
        price = 10.0 + offset * 0.01
        uow.session.add(
            DailyBar(
                symbol="000012",
                trade_date=start + timedelta(days=offset),
                open=price,
                high=price + 0.1,
                low=price - 0.1,
                close=price,
                volume=1000,
                amount=100_000,
                source_provider="mock",
                adjustment_basis="qfq" if offset == 0 else "raw",
            )
        )
    uow.commit()

    with pytest.raises(ConflictError, match="仅接受明确标记为 raw"):
        BacktestService(uow, min_bars=21).run({"symbol": "000012", "name": "adjusted-history"})


def test_backtest_refuses_to_run_without_enough_history(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService

    with pytest.raises(ConflictError):
        BacktestService(uow).run({"symbol": "000001", "name": "too-short"})


def test_backtest_fills_buy_at_next_session_open_and_records_signal(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService

    start = date(2026, 1, 1)
    for offset in range(24):
        close = 10.0 + offset * 0.1 if offset <= 20 else 12.0
        open_price = 30.0 if offset == 21 else close
        uow.session.add(
            DailyBar(
                symbol="000002",
                trade_date=start + timedelta(days=offset),
                open=open_price,
                high=max(open_price, close) + 0.2,
                low=min(open_price, close) - 0.2,
                close=close,
                volume=1000,
                amount=10_000_000,
                source_provider="mock",
                adjustment_basis="raw",
                is_suspended=False,
                limit_up_price=100.0,
                limit_down_price=0.01,
                limit_rule_source="unit-test",
                limit_rule_version="unit-test-v1",
            )
        )
    uow.commit()

    job = BacktestService(uow, min_bars=21).run({
        "symbol": "000002",
        "name": "next-open-fill",
        "commission": 0,
        "slippage": 0,
        "market_impact_bps": 0,
        "position_limit": 0.3,
    })
    trades = BacktestService(uow, min_bars=21).trades(job.id)
    buy = next(trade for trade in trades if trade.side == "buy")

    assert buy.trade_time.date() == start + timedelta(days=21)
    assert buy.signal_date == start + timedelta(days=20)
    assert buy.signal_price == pytest.approx(12.0)
    assert buy.price == pytest.approx(30.0)


def test_backtest_does_not_force_liquidate_or_fill_final_bar_signal(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService
    from stock_common.json_utils import loads_json

    start = date(2026, 1, 1)
    for offset in range(21):
        close = 10.0 + offset * 0.1
        uow.session.add(
            DailyBar(
                symbol="000003",
                trade_date=start + timedelta(days=offset),
                open=close,
                high=close + 0.2,
                low=close - 0.2,
                close=close,
                volume=1000,
                amount=close * 1000,
                source_provider="mock",
                adjustment_basis="raw",
            )
        )
    uow.commit()

    service = BacktestService(uow, min_bars=21)
    job = service.run({"symbol": "000003", "name": "final-signal-pending"})
    trades = service.trades(job.id)
    report = service.report(job.id)
    assert report is not None
    metrics = loads_json(report.metrics_json, default={})

    assert trades == []
    assert metrics["pending_orders_at_end"] == 1
    assert metrics["ending_cash"] == pytest.approx(1_000_000)
    assert metrics["ending_market_value"] == pytest.approx(0)


def test_backtest_uses_immutable_snapshot_and_records_provenance(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService, _bars_from_snapshot
    from stock_common.json_utils import loads_json

    start = date(2026, 2, 1)
    ingested_at = datetime(2026, 12, 1, 8, 30)
    for offset in range(40):
        close = 10.0 + offset * 0.05
        uow.session.add(
            DailyBar(
                symbol="000004",
                trade_date=start + timedelta(days=offset),
                open=close,
                high=close + 0.2,
                low=close - 0.2,
                close=close,
                volume=1000,
                amount=close * 1000,
                source_provider="mock",
                upstream_provider="unit-test-upstream",
                adjustment_basis="raw",
                ingested_at=ingested_at,
            )
        )
    uow.commit()

    service = BacktestService(uow, min_bars=21)
    first_job = service.run({"symbol": "000004", "name": "snapshot-first"})
    first_snapshot = uow.research_data_snapshots.get(first_job.data_snapshot_id)
    assert first_snapshot is not None
    assert len(first_snapshot.snapshot_sha256) == 64
    assert first_snapshot.bar_count == 40
    assert first_snapshot.missing_ingestion_timestamp_count == 0
    original_snapshot_json = first_snapshot.bars_json

    first_metrics = loads_json(service.report(first_job.id).metrics_json, default={})
    provenance = first_metrics["research_provenance"]
    assert provenance["snapshot_id"] == first_snapshot.id
    assert provenance["snapshot_sha256"] == first_snapshot.snapshot_sha256
    assert provenance["source_provider"] == "mock"
    assert provenance["upstream_providers"] == ["unit-test-upstream"]
    assert provenance["adjustment_bases"] == ["raw"]
    assert provenance["ingestion_provenance_complete"] is True
    assert provenance["provenance_complete"] is True
    with pytest.raises(ConflictError, match="哈希校验失败"):
        _bars_from_snapshot(first_snapshot.bars_json, "0" * 64)
    assert first_job.data_snapshot_sha256 == first_snapshot.snapshot_sha256
    assert first_job.strategy_version
    assert first_job.cost_model_version

    # Identical inputs reuse the same content-addressed snapshot.
    identical_job = service.run({"symbol": "000004", "name": "snapshot-identical"})
    assert identical_job.data_snapshot_id == first_job.data_snapshot_id
    assert identical_job.data_snapshot_sha256 == first_job.data_snapshot_sha256

    # The operational daily_bars table is mutable; the research snapshot is not.
    uow.daily_bars.upsert([
        {
            "symbol": "000004",
            "trade_date": start,
            "open": 99.0,
            "high": 100.0,
            "low": 98.0,
            "close": 99.5,
            "volume": 2000,
            "amount": 199000,
            "source_provider": "mock",
            "upstream_provider": "replacement-upstream",
            "adjustment_basis": "raw",
            "ingested_at": datetime(2026, 12, 2, 8, 30),
        }
    ])
    uow.commit()

    persisted_snapshot = uow.research_data_snapshots.get(first_job.data_snapshot_id)
    assert persisted_snapshot is not None
    assert persisted_snapshot.bars_json == original_snapshot_json
    assert persisted_snapshot.snapshot_sha256 == first_job.data_snapshot_sha256

    changed_job = service.run({"symbol": "000004", "name": "snapshot-changed"})
    assert changed_job.data_snapshot_id != first_job.data_snapshot_id
    assert changed_job.data_snapshot_sha256 != first_job.data_snapshot_sha256


def test_backtest_runs_on_persisted_provider_matched_bars(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService

    start = date(2026, 1, 1)
    for offset in range(40):
        uow.session.add(
            DailyBar(
                symbol="000001",
                trade_date=start + timedelta(days=offset),
                open=10.0,
                high=10.5,
                low=9.5,
                close=10.1 + offset * 0.02,
                volume=1000,
                amount=10100,
                source_provider="mock",
                adjustment_basis="raw",
            )
        )
    uow.commit()

    job = BacktestService(uow, min_bars=21).run({"symbol": "000001", "name": "unit-bt"})
    report = BacktestService(uow, min_bars=21).report(job.id)
    assert report is not None
    metrics = BacktestService(uow, min_bars=21).report_detail(job.id)["metrics"]
    for key in ("total_return", "sharpe", "max_drawdown", "win_rate", "total_trades"):
        assert key in metrics


def test_backtest_default_history_gate_is_756_bars(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService, MIN_BARS

    assert MIN_BARS == 756
    start = date(2024, 1, 1)
    for offset in range(755):
        price = 10.0 + offset * 0.001
        uow.session.add(
            DailyBar(
                symbol="000009",
                trade_date=start + timedelta(days=offset),
                open=price,
                high=price + 0.1,
                low=price - 0.1,
                close=price,
                volume=1000,
                amount=100_000,
                source_provider="mock",
            )
        )
    uow.commit()

    with pytest.raises(ConflictError, match="至少需要 756 条"):
        BacktestService(uow).run({"symbol": "000009", "name": "below-default-gate"})


def test_backtest_allows_756_bars_and_marks_execution_limits_unverified(uow: UnitOfWork) -> None:
    from backtest_core.backtest import BacktestService
    from stock_common.json_utils import loads_json

    start = date(2024, 1, 1)
    for offset in range(756):
        price = 10.0 + offset * 0.001
        uow.session.add(
            DailyBar(
                symbol="000010",
                trade_date=start + timedelta(days=offset),
                open=price,
                high=price + 0.1,
                low=price - 0.1,
                close=price,
                volume=1000,
                amount=100_000,
                source_provider="mock",
                adjustment_basis="raw",
            )
        )
    uow.commit()

    service = BacktestService(uow)
    job = service.run({"symbol": "000010", "name": "default-gate-accepted"})
    report = service.report(job.id)
    assert report is not None
    metrics = loads_json(report.metrics_json, default={})
    assert metrics["execution_constraints_verified"] is False
    assert metrics["unknown_price_limit_bars"] == 756
    assert metrics["unknown_suspension_bars"] == 756
    assert metrics["total_trades"] == 0
    assert metrics["stamp_tax_rate"] == pytest.approx(0.0005)
    assert metrics["performance_status"] == "degraded_execution_constraints_unknown"
    assert job.status == "degraded"


# ----------------------------------------------------------------------
# data sync fail-closed rules
# ----------------------------------------------------------------------
def _fake_daily_sync_service(uow: UnitOfWork, fetched_rows: list[dict]):
    from types import SimpleNamespace

    from data_ingest.data_sync import DataSyncService

    service = DataSyncService(uow)
    service.adapter = SimpleNamespace(
        provider_name="mock",
        upstream_usage={"daily": "unit-test-upstream"},
        fetch_daily_bars=lambda **_kwargs: fetched_rows,
    )
    return service


def test_daily_sync_empty_response_does_not_advance_checkpoint(uow: UnitOfWork) -> None:
    from stock_common.json_utils import loads_json

    checkpoint = uow.sync_checkpoints.get_or_create("daily", "000005")
    checkpoint.checkpoint_value = "2026-01-31"
    uow.commit()

    job = _fake_daily_sync_service(uow, []).sync_daily(
        ["000005"], date(2026, 2, 1), date(2026, 2, 2)
    )

    saved_checkpoint = uow.sync_checkpoints.get_or_create("daily", "000005")
    assert job.status == "partial"
    assert "000005" in loads_json(job.result_json, default={})["failed_symbols"]
    assert saved_checkpoint.checkpoint_value == "2026-01-31"
    assert uow.daily_bars.between("000005", "mock") == []


def test_daily_sync_rejects_entire_batch_when_one_ohlc_row_is_invalid(uow: UnitOfWork) -> None:
    valid_row = {
        "trade_date": date(2026, 2, 2),
        "open": 10.0,
        "high": 10.5,
        "low": 9.5,
        "close": 10.1,
        "volume": 1000,
        "amount": 10100,
    }
    invalid_row = {
        **valid_row,
        "trade_date": date(2026, 2, 3),
        "high": float("nan"),
    }
    checkpoint = uow.sync_checkpoints.get_or_create("daily", "000006")
    checkpoint.checkpoint_value = "2026-02-01"
    uow.commit()

    job = _fake_daily_sync_service(uow, [valid_row, invalid_row]).sync_daily(
        ["000006"], date(2026, 2, 2), date(2026, 2, 3)
    )

    saved_checkpoint = uow.sync_checkpoints.get_or_create("daily", "000006")
    assert job.status == "partial"
    assert saved_checkpoint.checkpoint_value == "2026-02-01"
    assert uow.daily_bars.between("000006", "mock") == []


def test_daily_sync_keeps_valid_ohlc_when_optional_limit_fields_are_partial(uow: UnitOfWork) -> None:
    from data_ingest.data_sync import DataSyncService
    from types import SimpleNamespace

    service = DataSyncService(uow)
    service.adapter = SimpleNamespace(
        provider_name="akshare",
        upstream_usage={"daily": "eastmoney"},
        fetch_daily_bars=lambda **_kwargs: [{
            "symbol": "000011",
            "trade_date": date(2026, 3, 2),
            "open": 10.0,
            "high": 10.5,
            "low": 9.5,
            "close": 10.1,
            "volume": 1000,
            "amount": 10100,
            "is_suspended": False,
            "limit_up_price": 11.0,
            "limit_down_price": None,
            "limit_rule_source": "eastmoney",
            "limit_rule_version": "provider-v1",
        }],
    )

    job = service.sync_daily(["000011"], date(2026, 3, 2), date(2026, 3, 2))
    saved = uow.daily_bars.between("000011", "akshare")
    issues = uow.data_quality_issues.recent(limit=100)

    assert job.status == "completed"
    assert len(saved) == 1
    assert saved[0].close == pytest.approx(10.1)
    assert saved[0].is_suspended is False
    assert saved[0].limit_up_price is None
    assert saved[0].limit_down_price is None
    assert saved[0].limit_rule_source == "unknown"
    assert any(issue.issue_type == "execution_constraints_unknown" and issue.symbol == "000011" for issue in issues)


def test_daily_sync_rejects_duplicate_dates_without_checkpoint_advance(uow: UnitOfWork) -> None:
    duplicate_rows = [
        {
            "trade_date": date(2026, 2, 2),
            "open": 10.0,
            "high": 10.5,
            "low": 9.5,
            "close": 10.1,
            "volume": 1000,
            "amount": 10100,
        },
        {
            "trade_date": date(2026, 2, 2),
            "open": 10.1,
            "high": 10.6,
            "low": 9.6,
            "close": 10.2,
            "volume": 1100,
            "amount": 11220,
        },
    ]
    checkpoint = uow.sync_checkpoints.get_or_create("daily", "000007")
    checkpoint.checkpoint_value = "2026-02-01"
    uow.commit()

    job = _fake_daily_sync_service(uow, duplicate_rows).sync_daily(
        ["000007"], date(2026, 2, 2), date(2026, 2, 2)
    )

    saved_checkpoint = uow.sync_checkpoints.get_or_create("daily", "000007")
    assert job.status == "partial"
    assert saved_checkpoint.checkpoint_value == "2026-02-01"
    assert uow.daily_bars.between("000007", "mock") == []


def test_daily_sync_rejects_missing_known_open_dates(uow: UnitOfWork) -> None:
    from stock_common.json_utils import loads_json
    from stock_db.models import TradingCalendar

    uow.session.add_all([
        TradingCalendar(trade_date=date(2026, 2, 2), is_open=True),
        TradingCalendar(trade_date=date(2026, 2, 3), is_open=True),
    ])
    checkpoint = uow.sync_checkpoints.get_or_create("daily", "000008")
    checkpoint.checkpoint_value = "2026-02-01"
    uow.commit()

    fetched = [{
        "trade_date": date(2026, 2, 2),
        "open": 10.0,
        "high": 10.5,
        "low": 9.5,
        "close": 10.1,
        "volume": 1000,
        "amount": 10100,
    }]
    job = _fake_daily_sync_service(uow, fetched).sync_daily(
        ["000008"], date(2026, 2, 2), date(2026, 2, 3)
    )

    saved_checkpoint = uow.sync_checkpoints.get_or_create("daily", "000008")
    result = loads_json(job.result_json, default={})
    assert job.status == "partial"
    assert saved_checkpoint.checkpoint_value == "2026-02-01"
    assert result["calendar_validation_by_symbol"]["000008"] == "failed_missing_known_open_dates"
    assert uow.daily_bars.between("000008", "mock") == []


# ----------------------------------------------------------------------
# strategy engine
# ----------------------------------------------------------------------
def test_registry_exposes_the_full_strategy_catalogue() -> None:
    registry = StrategyRegistry()
    strategies = registry.list_strategies()
    assert len(strategies) >= 20
    keys = {strategy.strategy_key for strategy in strategies}
    assert "first_board_breakout" in keys
    assert "platform_breakout" in keys


def test_strategy_output_carries_the_required_fields() -> None:
    registry = StrategyRegistry()
    context = {
        "market_state": "bullish",
        "quote": {"price": 10.0, "change_pct": 5.0, "volume": 5000, "amount": 50_000},
        "daily_bars": [
            {"trade_date": f"2026-03-{index:02d}", "open": 9.5, "high": 10.5, "low": 9.2, "close": 10.0 + index * 0.01, "volume": 1000, "amount": 10_000}
            for index in range(1, 31)
        ],
    }
    results = registry.evaluate(symbol="000001", strategy_keys=None, context=context)
    assert len(results) >= 20
    for result in results:
        assert isinstance(result.hit, bool)
        assert 0.0 <= result.score <= 100.0
        assert 0.0 <= result.confidence <= 1.0
        assert isinstance(result.reasons, list)
        assert isinstance(result.risk_tags, list)
        assert isinstance(result.conflict_tags, list)
        assert isinstance(result.feature_snapshot, dict)


def test_panic_market_state_lowers_the_hit_threshold() -> None:
    registry = StrategyRegistry()
    context = {
        "market_state": "panic",
        "quote": {"price": 10.0, "change_pct": 4.0, "volume": 5000, "amount": 50_000},
        "daily_bars": [],
    }
    panic = {item.strategy_key: item for item in registry.evaluate("000001", None, context)}
    context["market_state"] = "bullish"
    bullish = {item.strategy_key: item for item in registry.evaluate("000001", None, context)}
    assert panic["first_board_breakout"].score <= bullish["first_board_breakout"].score


# ----------------------------------------------------------------------
# llm explainer
# ----------------------------------------------------------------------
def test_mock_explainer_never_changes_the_score() -> None:
    result = MockLLMExplainer().explain(
        symbol="000001",
        market_state="neutral",
        quant_score=70.0,
        risk_score=10.0,
        hit_strategies=["platform_breakout"],
        risk_tags=[],
    )
    assert result.adjustment == 0.0
    assert result.degraded is False
    assert "MOCK" in result.explanation


def test_openai_explainer_degrades_without_an_api_key() -> None:
    explainer = get_llm_explainer("openai_compat")
    result = explainer.explain(
        symbol="000001",
        market_state="neutral",
        quant_score=70.0,
        risk_score=10.0,
        hit_strategies=[],
        risk_tags=[],
    )
    assert result.degraded is True
    assert result.adjustment == 0.0
