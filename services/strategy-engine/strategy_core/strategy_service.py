"""Strategy lifecycle service.

Owns the persistence side of the strategy centre: definitions, enable/disable
state and parameter version history. The scoring rules themselves live in
strategy_engine.
"""

from __future__ import annotations

from stock_common.clock import utcnow
from stock_common.json_utils import dumps_json, loads_json
from stock_db.models import StrategyDefinition, StrategyParamVersion, StrategyRun, StrategySignal
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit
from strategy_core.promotion import validation_report_issue
from strategy_core.strategy_engine import StrategyRegistry


class StrategyService:
    """CRUD and evaluation for the strategy catalogue."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.registry = StrategyRegistry()

    # ------------------------------------------------------------------
    # definitions
    # ------------------------------------------------------------------
    def ensure_definitions(self) -> list[StrategyDefinition]:
        """Materialise the built-in strategies on first use."""
        rows = self.uow.strategy_definitions.all()
        if rows:
            return rows
        for strategy in self.registry.list_strategies():
            self.uow.session.add(
                StrategyDefinition(
                    strategy_key=strategy.strategy_key,
                    strategy_name=strategy.strategy_name,
                    category=strategy.category,
                    version="1.0.0",
                    enabled=True,
                    validation_status="disabled",
                    validation_report_json="{}",
                    default_params="{}",
                    risk_level=strategy.risk_level,
                    description=f"{strategy.strategy_name} rule template",
                )
            )
        self.uow.commit()
        return self.uow.strategy_definitions.all()

    def list_definitions(self) -> list[StrategyDefinition]:
        return self.ensure_definitions()

    def get_definition(self, strategy_key: str) -> StrategyDefinition | None:
        self.ensure_definitions()
        return self.uow.strategy_definitions.by_key(strategy_key)

    def toggle(self, strategy_key: str, enabled: bool) -> StrategyDefinition | None:
        row = self.get_definition(strategy_key)
        if row is None:
            return None
        row.enabled = enabled
        self.uow.commit()
        self.uow.refresh(row)
        return row

    def set_validation_status(
        self, strategy_key: str, status: str, report: dict | None = None
    ) -> StrategyDefinition | None:
        """Persist validation evidence; only a complete passing report can promote."""
        allowed = {"pending", "passed", "failed", "disabled"}
        if status not in allowed:
            raise ValueError(f"unsupported validation status: {status}")
        evidence = report or {}
        if status == "passed":
            issue = validation_report_issue(evidence)
            if issue:
                raise ValueError(f"strategy promotion rejected: {issue}")
        row = self.get_definition(strategy_key)
        if row is None:
            return None
        row.validation_status = status
        row.validation_report_json = dumps_json(evidence)
        write_audit(
            self.uow.audit_logs,
            action="strategy.validation_status",
            detail=(
                f"strategy_key={strategy_key}; status={status}; "
                f"validation_method={evidence.get('validation_method', 'unknown')}; "
                f"promotion_eligible={evidence.get('promotion_eligible', False)}"
            ),
        )
        self.uow.commit()
        self.uow.refresh(row)
        return row

    def update_params(self, strategy_key: str, version: str, params: dict) -> tuple[str, str]:
        self.uow.session.add(
            StrategyParamVersion(
                strategy_key=strategy_key,
                version=version,
                params_json=dumps_json(params),
            )
        )
        row = self.get_definition(strategy_key)
        if row is not None:
            row.version = version
            row.default_params = dumps_json(params)
        self.uow.commit()
        return strategy_key, version

    def param_history(self, strategy_key: str) -> list[StrategyParamVersion]:
        return self.uow.strategy_param_versions.history(strategy_key)

    # ------------------------------------------------------------------
    # evaluation
    # ------------------------------------------------------------------
    def _persist_signals(self, run: StrategyRun, results: list) -> None:
        for item in results:
            self.uow.session.add(
                StrategySignal(
                    strategy_run_id=run.id,
                    symbol=item.symbol,
                    strategy_key=item.strategy_key,
                    hit=item.hit,
                    score=item.score,
                    confidence=item.confidence,
                    reasons=dumps_json(item.reasons),
                    risk_tags=dumps_json(item.risk_tags),
                    feature_snapshot=dumps_json(item.feature_snapshot),
                    market_fit_score=item.market_fit_score,
                    conflict_tags=dumps_json(item.conflict_tags),
                    created_at=utcnow(),
                )
            )

    def evaluate(self, symbol: str, strategy_keys: list[str] | None, context: dict) -> tuple[int, list]:
        self.ensure_definitions()
        run = StrategyRun(
            scope="single" if symbol else "batch",
            symbol=symbol,
            status="completed",
        )
        self.uow.session.add(run)
        self.uow.flush()

        results = self.registry.evaluate(
            symbol=symbol, strategy_keys=strategy_keys, context=context
        )
        self._persist_signals(run, results)
        self.uow.commit()
        return run.id, results

    def evaluate_batch(
        self,
        items: list[tuple[str, dict]],
        strategy_keys: list[str] | None = None,
    ) -> tuple[int, list]:
        """Evaluate many symbols inside a single strategy run.

        The research pipeline needs the per-strategy hit statistics for a
        whole universe, and one run keeps that summary consistent.
        """
        self.ensure_definitions()
        run = StrategyRun(scope="batch", symbol="", status="completed")
        self.uow.session.add(run)
        self.uow.flush()
        results: list = []
        for symbol, context in items:
            results.extend(
                self.registry.evaluate(
                    symbol=symbol, strategy_keys=strategy_keys, context=context
                )
            )
        self._persist_signals(run, results)
        self.uow.commit()
        return run.id, results
