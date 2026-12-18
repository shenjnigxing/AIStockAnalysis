"""Unit of work: one session, many repositories.

Services depend on this object instead of a raw SQLAlchemy session, so the
domain layer never builds a query and the persistence layer never makes a
business decision.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from stock_db.repositories.backtest import (
    BacktestCompareRepository,
    BacktestEquityCurveRepository,
    BacktestJobRepository,
    BacktestReportRepository,
    BacktestTradeRepository,
    ResearchDataSnapshotRepository,
)
from stock_db.repositories.market_state import MarketStateSnapshotRepository
from stock_db.repositories.market import (
    DailyBarRepository,
    EventFeedRepository,
    MinuteBarRepository,
    RealtimeQuoteRepository,
    StockMasterRepository,
    TradingCalendarRepository,
)
from stock_db.repositories.notification import NotificationRepository
from stock_db.repositories.recommendation import (
    RecommendationResultRepository,
    RecommendationRunRepository,
    RecommendationSnapshotRepository,
)
from stock_db.repositories.pipeline import ResearchPipelineRunRepository
from stock_db.repositories.pit_universe import SecurityPITSnapshotRepository
from stock_db.repositories.replay import ReplayCommentRepository, ReplayRecordRepository
from stock_db.repositories.risk import (
    KillSwitchRepository,
    RiskConfigRepository,
    RiskEventRepository,
)
from stock_db.repositories.screener import (
    ScreenerCandidateRepository,
    ScreenerPresetRepository,
    ScreenerRunRepository,
)
from stock_db.repositories.strategy import (
    StrategyDefinitionRepository,
    StrategyLiveWhitelistRepository,
    StrategyParamVersionRepository,
    StrategyRunRepository,
    StrategySignalRepository,
)
from stock_db.repositories.sync import (
    DataQualityIssueRepository,
    SyncCheckpointRepository,
    SyncJobRepository,
)
from stock_db.repositories.system import AuditLogRepository, SystemConfigRepository
from stock_db.repositories.trading import (
    BrokerStatusRepository,
    LiveAssetRepository,
    LiveOrderRepository,
    LivePositionRepository,
    LiveTradeRepository,
    OrderPreviewRepository,
    PaperAccountRepository,
    PaperAssetRepository,
    PaperOrderRepository,
    PaperPositionRepository,
    PaperTradeRepository,
)
from stock_db.session import get_session_factory


class UnitOfWork:
    """Aggregates every repository that shares one database session."""

    def __init__(self, session: Session) -> None:
        self.session = session

        self.stock_master = StockMasterRepository(session)
        self.security_pit_snapshots = SecurityPITSnapshotRepository(session)
        self.market_state_snapshots = MarketStateSnapshotRepository(session)
        self.trading_calendar = TradingCalendarRepository(session)
        self.event_feed = EventFeedRepository(session)
        self.daily_bars = DailyBarRepository(session)
        self.minute_bars = MinuteBarRepository(session)
        self.realtime_quotes = RealtimeQuoteRepository(session)

        self.sync_jobs = SyncJobRepository(session)
        self.sync_checkpoints = SyncCheckpointRepository(session)
        self.data_quality_issues = DataQualityIssueRepository(session)

        self.screener_runs = ScreenerRunRepository(session)
        self.screener_candidates = ScreenerCandidateRepository(session)
        self.screener_presets = ScreenerPresetRepository(session)

        self.strategy_definitions = StrategyDefinitionRepository(session)
        self.strategy_param_versions = StrategyParamVersionRepository(session)
        self.strategy_runs = StrategyRunRepository(session)
        self.strategy_signals = StrategySignalRepository(session)
        self.strategy_live_whitelist = StrategyLiveWhitelistRepository(session)

        self.recommendation_runs = RecommendationRunRepository(session)
        self.recommendations = RecommendationResultRepository(session)
        self.recommendation_snapshots = RecommendationSnapshotRepository(session)

        self.research_data_snapshots = ResearchDataSnapshotRepository(session)
        self.backtest_jobs = BacktestJobRepository(session)
        self.backtest_reports = BacktestReportRepository(session)
        self.backtest_trades = BacktestTradeRepository(session)
        self.backtest_equity_curves = BacktestEquityCurveRepository(session)
        self.backtest_compares = BacktestCompareRepository(session)

        self.paper_accounts = PaperAccountRepository(session)
        self.paper_orders = PaperOrderRepository(session)
        self.paper_trades = PaperTradeRepository(session)
        self.paper_positions = PaperPositionRepository(session)
        self.paper_assets = PaperAssetRepository(session)

        self.order_previews = OrderPreviewRepository(session)
        self.live_orders = LiveOrderRepository(session)
        self.live_trades = LiveTradeRepository(session)
        self.live_positions = LivePositionRepository(session)
        self.live_assets = LiveAssetRepository(session)
        self.broker_status = BrokerStatusRepository(session)

        self.risk_configs = RiskConfigRepository(session)
        self.risk_events = RiskEventRepository(session)
        self.kill_switch = KillSwitchRepository(session)

        self.notifications = NotificationRepository(session)
        self.replay_records = ReplayRecordRepository(session)
        self.replay_comments = ReplayCommentRepository(session)
        self.system_configs = SystemConfigRepository(session)
        self.audit_logs = AuditLogRepository(session)
        self.pipeline_runs = ResearchPipelineRunRepository(session)

    # ------------------------------------------------------------------
    # transaction control
    # ------------------------------------------------------------------
    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    def flush(self) -> None:
        self.session.flush()

    def refresh(self, instance) -> None:
        self.session.refresh(instance)

    # ------------------------------------------------------------------
    # construction helpers
    # ------------------------------------------------------------------
    @classmethod
    def for_session(cls, session: Session) -> "UnitOfWork":
        return cls(session)

    @classmethod
    def create(cls) -> "UnitOfWork":
        """Open a new unit of work with its own session."""
        return cls(get_session_factory()())

    def close(self) -> None:
        self.session.close()
