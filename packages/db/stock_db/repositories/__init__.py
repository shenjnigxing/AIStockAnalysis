"""Repository layer.

Repositories own every SQL statement in the system. Services receive a unit of
work and never build queries themselves, and HTTP handlers never touch the
database at all.
"""

from stock_db.repositories.backtest import (
    BacktestCompareRepository,
    BacktestEquityCurveRepository,
    BacktestJobRepository,
    BacktestReportRepository,
    BacktestTradeRepository,
)
from stock_db.repositories.base import BaseRepository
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
from stock_db.repositories.replay import ReplayCommentRepository, ReplayRecordRepository
from stock_db.repositories.risk import KillSwitchRepository, RiskConfigRepository, RiskEventRepository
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
from stock_db.repositories.unit_of_work import UnitOfWork

__all__ = [
    "AuditLogRepository",
    "BacktestCompareRepository",
    "BacktestEquityCurveRepository",
    "BacktestJobRepository",
    "BacktestReportRepository",
    "BacktestTradeRepository",
    "BaseRepository",
    "BrokerStatusRepository",
    "DailyBarRepository",
    "DataQualityIssueRepository",
    "EventFeedRepository",
    "KillSwitchRepository",
    "LiveAssetRepository",
    "LiveOrderRepository",
    "LivePositionRepository",
    "LiveTradeRepository",
    "MinuteBarRepository",
    "NotificationRepository",
    "OrderPreviewRepository",
    "PaperAccountRepository",
    "PaperAssetRepository",
    "PaperOrderRepository",
    "PaperPositionRepository",
    "PaperTradeRepository",
    "RecommendationResultRepository",
    "RecommendationRunRepository",
    "RecommendationSnapshotRepository",
    "RealtimeQuoteRepository",
    "ResearchPipelineRunRepository",
    "ReplayCommentRepository",
    "ReplayRecordRepository",
    "RiskConfigRepository",
    "RiskEventRepository",
    "ScreenerCandidateRepository",
    "ScreenerPresetRepository",
    "ScreenerRunRepository",
    "StockMasterRepository",
    "StrategyDefinitionRepository",
    "StrategyLiveWhitelistRepository",
    "StrategyParamVersionRepository",
    "StrategyRunRepository",
    "StrategySignalRepository",
    "SyncCheckpointRepository",
    "SyncJobRepository",
    "SystemConfigRepository",
    "TradingCalendarRepository",
    "UnitOfWork",
]
