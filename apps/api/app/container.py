"""Composition root.

This is the only place that knows how domain services are assembled. Routes
ask the container for a service; they never build one themselves.
"""

from __future__ import annotations

from backtest_core.backtest import BacktestService
from broker_adapter_core.live_trading import LiveTradingService
from data_ingest.data_sync import DataSyncService
from notification_core.system_ops import (
    AdminService,
    InitWizardService,
    NotificationService,
    ReplayService,
    SettingsService,
)
from paper_trading_core.paper_trading import PaperTradingService
from recommendation_core.recommendation import RecommendationService
from research_core.pipeline import ResearchPipelineService
from risk_core.risk import RiskService
from screener_core.screener import ScreenerService
from strategy_core.backtest_adapter import StrategyBacktestEvaluator
from stock_db.repositories.unit_of_work import UnitOfWork


def data_sync(uow: UnitOfWork) -> DataSyncService:
    return DataSyncService(uow)


def screener(uow: UnitOfWork) -> ScreenerService:
    return ScreenerService(uow)


def recommendation(uow: UnitOfWork) -> RecommendationService:
    return RecommendationService(uow)


def backtest(uow: UnitOfWork) -> BacktestService:
    return BacktestService(uow, entry_signal_provider=StrategyBacktestEvaluator())


def paper(uow: UnitOfWork) -> PaperTradingService:
    return PaperTradingService(uow)


def live(uow: UnitOfWork) -> LiveTradingService:
    return LiveTradingService(uow)


def risk(uow: UnitOfWork) -> RiskService:
    return RiskService(uow)


def notifications(uow: UnitOfWork) -> NotificationService:
    return NotificationService(uow)


def settings_service(uow: UnitOfWork) -> SettingsService:
    return SettingsService(uow)


def init_wizard(uow: UnitOfWork) -> InitWizardService:
    return InitWizardService(uow)


def replay(uow: UnitOfWork) -> ReplayService:
    return ReplayService(uow)


def admin(uow: UnitOfWork) -> AdminService:
    return AdminService(uow)


def pipeline(uow: UnitOfWork) -> ResearchPipelineService:
    return ResearchPipelineService(uow)
