"""Strategy repositories."""

from __future__ import annotations

from sqlalchemy import desc, select

from stock_db.models import (
    StrategyDefinition,
    StrategyLiveWhitelist,
    StrategyParamVersion,
    StrategyRun,
    StrategySignal,
)
from stock_db.repositories.base import BaseRepository


class StrategyDefinitionRepository(BaseRepository[StrategyDefinition]):
    model = StrategyDefinition

    def all(self) -> list[StrategyDefinition]:
        return list(self.session.scalars(select(StrategyDefinition).order_by(StrategyDefinition.strategy_key)).all())

    def by_key(self, strategy_key: str) -> StrategyDefinition | None:
        return self.session.scalar(
            select(StrategyDefinition).where(StrategyDefinition.strategy_key == strategy_key)
        )

    def enabled_keys(self) -> list[str]:
        """Return only enabled strategies with a passed validation report."""
        stmt = select(StrategyDefinition.strategy_key).where(
            StrategyDefinition.enabled.is_(True),
            StrategyDefinition.validation_status == "passed",
        )
        return [str(key) for key in self.session.scalars(stmt).all()]


class StrategyParamVersionRepository(BaseRepository[StrategyParamVersion]):
    model = StrategyParamVersion

    def history(self, strategy_key: str) -> list[StrategyParamVersion]:
        stmt = (
            select(StrategyParamVersion)
            .where(StrategyParamVersion.strategy_key == strategy_key)
            .order_by(desc(StrategyParamVersion.created_at))
        )
        return list(self.session.scalars(stmt).all())


class StrategyRunRepository(BaseRepository[StrategyRun]):
    model = StrategyRun

    def recent(self, limit: int = 20) -> list[StrategyRun]:
        stmt = select(StrategyRun).order_by(desc(StrategyRun.created_at)).limit(limit)
        return list(self.session.scalars(stmt).all())


class StrategySignalRepository(BaseRepository[StrategySignal]):
    model = StrategySignal

    def for_run(self, run_id: int) -> list[StrategySignal]:
        stmt = select(StrategySignal).where(StrategySignal.strategy_run_id == run_id)
        return list(self.session.scalars(stmt).all())


class StrategyLiveWhitelistRepository(BaseRepository[StrategyLiveWhitelist]):
    model = StrategyLiveWhitelist

    def enabled_keys(self) -> list[str]:
        stmt = select(StrategyLiveWhitelist.strategy_key).where(
            StrategyLiveWhitelist.enabled.is_(True)
        )
        return [str(key) for key in self.session.scalars(stmt).all()]
