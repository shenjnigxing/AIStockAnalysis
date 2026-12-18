"""ORM models for the whole system.

All timestamps are naive UTC and are produced by stock_common.clock.utcnow.
The previous implementation mixed datetime.utcnow (naive) with
datetime.now(timezone.utc) (aware), which made comparisons between columns
and business logic inconsistent.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from stock_common.clock import utcnow
from stock_db.base import Base


class StockMaster(Base):
    __tablename__ = "stock_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    market: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class TradingCalendar(Base):
    __tablename__ = "trading_calendar"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, unique=True, index=True)
    is_open: Mapped[bool] = mapped_column(default=True)


class EventFeed(Base):
    """Announcements, earnings and other catalysts used by event strategies."""

    __tablename__ = "event_feeds"
    __table_args__ = (UniqueConstraint("symbol", "event_date", "event_type", name="uq_event_symbol_date_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    event_type: Mapped[str] = mapped_column(String(32), index=True, default="announcement")
    title: Mapped[str] = mapped_column(String(256), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    upstream_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    source_url: Mapped[str] = mapped_column(String(1024), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DailyBar(Base):
    __tablename__ = "daily_bars"
    __table_args__ = (UniqueConstraint("symbol", "trade_date", name="uq_daily_symbol_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, default=0)
    amount: Mapped[float] = mapped_column(Float, default=0)
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    upstream_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    adjustment_basis: Mapped[str] = mapped_column(String(16), default="unknown", server_default="unknown", nullable=False)
    # Local ingestion time; null on legacy rows whose fetch time was not recorded.
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Nullable means the upstream did not provide enough evidence to verify execution constraints.
    is_suspended: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    limit_up_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    limit_down_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    limit_rule_source: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    limit_rule_version: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)


class MinuteBar(Base):
    __tablename__ = "minute_bars"
    __table_args__ = (UniqueConstraint("symbol", "bar_time", name="uq_minute_symbol_time"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    bar_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, default=0)
    amount: Mapped[float] = mapped_column(Float, default=0)
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    upstream_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)


class RealtimeQuote(Base):
    __tablename__ = "realtime_quotes"
    __table_args__ = (UniqueConstraint("symbol", "quote_time", name="uq_quote_symbol_time"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    quote_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    price: Mapped[float] = mapped_column(Float)
    change_pct: Mapped[float] = mapped_column(Float, default=0)
    volume: Mapped[float] = mapped_column(Float, default=0)
    amount: Mapped[float] = mapped_column(Float, default=0)
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    upstream_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)


class ResearchPipelineRun(Base):
    """One end to end research pipeline execution."""

    __tablename__ = "research_pipeline_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="completed")
    market_state: Mapped[str] = mapped_column(String(16), default="neutral")
    provider: Mapped[str] = mapped_column(String(32), default="unknown")
    universe_json: Mapped[str] = mapped_column(Text, default="[]")
    steps_json: Mapped[str] = mapped_column(Text, default="[]")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SyncJob(Base):
    __tablename__ = "sync_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_type: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="queued")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    error_message: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class SyncCheckpoint(Base):
    __tablename__ = "sync_checkpoints"
    __table_args__ = (UniqueConstraint("job_type", "scope_key", name="uq_checkpoint_type_scope"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_type: Mapped[str] = mapped_column(String(64), index=True)
    scope_key: Mapped[str] = mapped_column(String(64), index=True)
    checkpoint_value: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class DataQualityIssue(Base):
    __tablename__ = "data_quality_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    issue_type: Mapped[str] = mapped_column(String(64), index=True)
    symbol: Mapped[str] = mapped_column(String(16), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ScreenerPreset(Base):
    __tablename__ = "screener_presets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ScreenerRun(Base):
    __tablename__ = "screener_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mode: Mapped[str] = mapped_column(String(32), default="intraday")
    status: Mapped[str] = mapped_column(String(32), default="completed")
    filters_json: Mapped[str] = mapped_column(Text, default="{}")
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ScreenerCandidate(Base):
    __tablename__ = "screener_candidates"
    __table_args__ = (UniqueConstraint("screener_run_id", "symbol", name="uq_screener_run_symbol"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    screener_run_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    base_score: Mapped[float] = mapped_column(Float, default=0)
    rank_no: Mapped[int] = mapped_column(Integer, default=0)
    filter_snapshot: Mapped[str] = mapped_column(Text, default="{}")
    tags: Mapped[str] = mapped_column(Text, default="[]")
    risk_hints: Mapped[str] = mapped_column(Text, default="[]")


class StrategyDefinition(Base):
    __tablename__ = "strategy_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    strategy_name: Mapped[str] = mapped_column(String(128))
    category: Mapped[str] = mapped_column(String(64), default="generic")
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # A strategy is excluded from recommendation scoring until an auditable
    # walk-forward + sealed-holdout report explicitly promotes it.
    validation_status: Mapped[str] = mapped_column(String(16), default="disabled", server_default="disabled", nullable=False)
    validation_report_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}", nullable=False)
    market_states: Mapped[str] = mapped_column(Text, default='["bullish","neutral","weak"]')
    default_params: Mapped[str] = mapped_column(Text, default="{}")
    risk_level: Mapped[str] = mapped_column(String(32), default="medium")
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SecurityPITSnapshot(Base):
    """Append-only point-in-time security classification and market-cap snapshot."""

    __tablename__ = "security_pit_snapshots"
    __table_args__ = (
        UniqueConstraint("symbol", "trade_date", name="uq_security_pit_symbol_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    security_name: Mapped[str] = mapped_column(String(128), default="")
    is_st: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    industry_standard: Mapped[str] = mapped_column(String(64), default="")
    industry_code: Mapped[str] = mapped_column(String(64), default="")
    industry_name: Mapped[str] = mapped_column(String(128), default="")
    total_market_cap: Mapped[float | None] = mapped_column(Float, nullable=True, comment="CNY")
    float_market_cap: Mapped[float | None] = mapped_column(Float, nullable=True, comment="CNY")
    source_as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    upstream_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MarketStateSnapshot(Base):
    """Append-only daily market-regime evidence with explicit availability time."""

    __tablename__ = "market_state_snapshots"
    __table_args__ = (
        UniqueConstraint("trade_date", name="uq_market_state_trade_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    market_state: Mapped[str] = mapped_column(String(16))
    benchmark_symbol: Mapped[str] = mapped_column(String(16))
    index_return_pct: Mapped[float] = mapped_column(Float)
    advances: Mapped[int] = mapped_column(Integer)
    declines: Mapped[int] = mapped_column(Integer)
    unchanged: Mapped[int] = mapped_column(Integer)
    total_amount: Mapped[float] = mapped_column(Float, comment="CNY")
    volatility_pct: Mapped[float] = mapped_column(Float)
    source_as_of_at: Mapped[datetime] = mapped_column(DateTime)
    published_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    upstream_provider: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    evidence_sha256: Mapped[str] = mapped_column(String(64))
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class StrategyParamVersion(Base):
    __tablename__ = "strategy_param_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[str] = mapped_column(String(32), index=True)
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class StrategyRun(Base):
    __tablename__ = "strategy_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(32), default="batch")
    symbol: Mapped[str] = mapped_column(String(16), default="")
    status: Mapped[str] = mapped_column(String(32), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class StrategySignal(Base):
    __tablename__ = "strategy_signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_run_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True)
    hit: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[float] = mapped_column(Float, default=0)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    reasons: Mapped[str] = mapped_column(Text, default="[]")
    risk_tags: Mapped[str] = mapped_column(Text, default="[]")
    feature_snapshot: Mapped[str] = mapped_column(Text, default="{}")
    market_fit_score: Mapped[float] = mapped_column(Float, default=0)
    conflict_tags: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RecommendationRun(Base):
    __tablename__ = "recommendation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String(32), default="completed")
    market_state: Mapped[str] = mapped_column(String(16), default="neutral")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RecommendationResult(Base):
    __tablename__ = "recommendations"
    __table_args__ = (UniqueConstraint("recommendation_run_id", "symbol", name="uq_rec_run_symbol"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recommendation_run_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    final_rank: Mapped[int] = mapped_column(Integer, default=0)
    recommendation_level: Mapped[str] = mapped_column(String(8), default="C")
    total_score: Mapped[float] = mapped_column(Float, default=0)
    quant_score: Mapped[float] = mapped_column(Float, default=0)
    risk_score: Mapped[float] = mapped_column(Float, default=0)
    llm_score_adjustment: Mapped[float] = mapped_column(Float, default=0)
    hit_strategies: Mapped[str] = mapped_column(Text, default="[]")
    reasons: Mapped[str] = mapped_column(Text, default="[]")
    llm_explanation: Mapped[str] = mapped_column(Text, default="")
    counter_arguments: Mapped[str] = mapped_column(Text, default="[]")
    risk_tags: Mapped[str] = mapped_column(Text, default="[]")
    action_suggestion: Mapped[str] = mapped_column(String(64), default="observe")
    confidence_level: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RecommendationSnapshot(Base):
    """Immutable history of a recommendation, used by the replay centre."""

    __tablename__ = "recommendation_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recommendation_run_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    recommendation_level: Mapped[str] = mapped_column(String(8), default="C")
    total_score: Mapped[float] = mapped_column(Float, default=0)
    snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ResearchDataSnapshot(Base):
    """Append-only, normalised market data captured for reproducible research."""

    __tablename__ = "research_data_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    source_provider: Mapped[str] = mapped_column(String(32), default="unknown")
    upstream_providers_json: Mapped[str] = mapped_column(Text, default="[]")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    bar_count: Mapped[int] = mapped_column(Integer, default=0)
    normalization_version: Mapped[str] = mapped_column(String(32), default="daily-bars-v1")
    missing_ingestion_timestamp_count: Mapped[int] = mapped_column(Integer, default=0)
    bars_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BacktestJob(Base):
    __tablename__ = "backtest_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128))
    job_type: Mapped[str] = mapped_column(String(32), default="strategy")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    data_snapshot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_snapshot_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    code_commit_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    strategy_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cost_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BacktestReport(Base):
    __tablename__ = "backtest_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BacktestTrade(Base):
    __tablename__ = "backtest_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16))
    side: Mapped[str] = mapped_column(String(8))
    price: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer)
    trade_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    signal_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    signal_price: Mapped[float | None] = mapped_column(Float, nullable=True)


class BacktestEquityCurve(Base):
    __tablename__ = "backtest_equity_curves"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(Integer, index=True)
    point_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    equity: Mapped[float] = mapped_column(Float, default=0)


class BacktestCompareRecord(Base):
    """Links two backtest jobs so results can be compared."""

    __tablename__ = "backtest_compare_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    base_job_id: Mapped[int] = mapped_column(Integer, index=True)
    compare_job_id: Mapped[int] = mapped_column(Integer, index=True)
    diff_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PaperAccount(Base):
    __tablename__ = "paper_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_name: Mapped[str] = mapped_column(String(64), unique=True, default="default")
    initial_cash: Mapped[float] = mapped_column(Float, default=1_000_000)
    cash: Mapped[float] = mapped_column(Float, default=1_000_000)
    frozen_cash: Mapped[float] = mapped_column(Float, default=0)
    total_assets: Mapped[float] = mapped_column(Float, default=1_000_000)
    market_value: Mapped[float] = mapped_column(Float, default=0)
    daily_pnl: Mapped[float] = mapped_column(Float, default=0)
    total_pnl: Mapped[float] = mapped_column(Float, default=0)
    last_valuation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PaperOrder(Base):
    __tablename__ = "paper_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    side: Mapped[str] = mapped_column(String(8))
    price: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="created")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PaperTrade(Base):
    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    side: Mapped[str] = mapped_column(String(8))
    price: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer)
    trade_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PaperPosition(Base):
    __tablename__ = "paper_positions"
    __table_args__ = (UniqueConstraint("account_id", "symbol", name="uq_paper_pos_account_symbol"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    avg_price: Mapped[float] = mapped_column(Float, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PaperAsset(Base):
    __tablename__ = "paper_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(Integer, index=True)
    snapshot_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    total_assets: Mapped[float] = mapped_column(Float, default=0)
    cash: Mapped[float] = mapped_column(Float, default=0)
    market_value: Mapped[float] = mapped_column(Float, default=0)


class OrderPreview(Base):
    __tablename__ = "order_previews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    side: Mapped[str] = mapped_column(String(8))
    price: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(32), default="pass")
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LiveOrder(Base):
    __tablename__ = "live_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    side: Mapped[str] = mapped_column(String(8))
    price: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="draft")
    broker_order_id: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class LiveTrade(Base):
    __tablename__ = "live_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    symbol: Mapped[str] = mapped_column(String(16))
    side: Mapped[str] = mapped_column(String(8))
    price: Mapped[float] = mapped_column(Float)
    quantity: Mapped[int] = mapped_column(Integer)
    trade_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LivePosition(Base):
    __tablename__ = "live_positions"
    __table_args__ = (UniqueConstraint("symbol", name="uq_live_position_symbol"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    avg_price: Mapped[float] = mapped_column(Float, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class LiveAsset(Base):
    __tablename__ = "live_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    total_assets: Mapped[float] = mapped_column(Float, default=0)
    cash: Mapped[float] = mapped_column(Float, default=0)
    market_value: Mapped[float] = mapped_column(Float, default=0)


class BrokerSessionStatus(Base):
    __tablename__ = "broker_status_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String(32), default="ok")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RiskConfig(Base):
    __tablename__ = "risk_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class RiskEvent(Base):
    __tablename__ = "risk_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    level: Mapped[str] = mapped_column(String(32), default="warning")
    summary: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class KillSwitchStatus(Base):
    __tablename__ = "kill_switch_status"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class StrategyLiveWhitelist(Base):
    """Explicit allow-list of strategies permitted to trade live."""

    __tablename__ = "strategy_live_whitelist"
    __table_args__ = (UniqueConstraint("strategy_key", name="uq_live_whitelist_strategy"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_type: Mapped[str] = mapped_column(String(32), index=True, default="system")
    level: Mapped[str] = mapped_column(String(16), default="info")
    title: Mapped[str] = mapped_column(String(128))
    body: Mapped[str] = mapped_column(Text, default="")
    dedupe_key: Mapped[str] = mapped_column(String(128), default="", index=True)
    status: Mapped[str] = mapped_column(String(16), default="unread")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ReplayRecord(Base):
    __tablename__ = "replay_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    strategy_key: Mapped[str] = mapped_column(String(64), index=True, default="")
    recommendation_level: Mapped[str] = mapped_column(String(8), default="C")
    record_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ReplayComment(Base):
    __tablename__ = "replay_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    replay_record_id: Mapped[int] = mapped_column(Integer, index=True)
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SystemConfig(Base):
    __tablename__ = "system_configs"
    __table_args__ = (UniqueConstraint("config_key", name="uq_system_config_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_key: Mapped[str] = mapped_column(String(64), index=True)
    config_value: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(128), index=True)
    actor: Mapped[str] = mapped_column(String(64), default="system")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SchemaMigration(Base):
    """Applied schema migration versions."""

    __tablename__ = "schema_migrations"

    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128))
    applied_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
