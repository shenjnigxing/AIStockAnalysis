"""Real Walk-forward orchestration over the production backtest execution engine.

Every training, OOS and sealed-holdout evaluation is a persisted BacktestJob.
The complete source range is first sealed as an immutable research snapshot;
all subsequent slices are decoded from that snapshot, not re-read from mutable
daily-bar rows.
"""
from __future__ import annotations

from hashlib import sha256
import json
from typing import Any, Mapping, Sequence

from backtest_core.backtest import (
    COST_MODEL_VERSION,
    NORMALIZATION_VERSION,
    BacktestService,
    _bars_from_snapshot,
    _snapshot_bar_rows,
)
from stock_common.errors import ConflictError
from stock_common.json_utils import loads_json
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork
from strategy_core.backtest_adapter import StrategyBacktestEvaluator
from backtest_core.walk_forward import WalkForwardConfig, run_walk_forward_validation


class WalkForwardBacktestService:
    """Run three OOS folds and one sealed holdout using actual backtest jobs."""

    def __init__(
        self,
        uow: UnitOfWork,
        backtest_service: BacktestService | None = None,
        evaluator: StrategyBacktestEvaluator | None = None,
    ) -> None:
        self.uow = uow
        self.backtest = backtest_service or BacktestService(
            uow, entry_signal_provider=evaluator or StrategyBacktestEvaluator()
        )
        self.evaluator = evaluator or self.backtest.entry_signal_provider or StrategyBacktestEvaluator()

    @staticmethod
    def _promotion_check(
        fold_metrics: Sequence[Mapping[str, Any]],
        holdout_metrics: Mapping[str, Any],
    ) -> bool:
        """Conservative fixed promotion gate; all OOS folds and holdout must pass."""
        for metrics in [*fold_metrics, holdout_metrics]:
            if (
                float(metrics["annual_return"]) <= float(metrics["benchmark_return"])
                or float(metrics["sharpe"]) < 1.0
                or not 0.0 <= float(metrics["max_drawdown"]) <= 0.25
                or float(metrics["calmar"]) < 0.8
                or float(metrics["pnl_ratio"]) < 1.0
                or metrics.get("execution_constraints_verified") is not True
            ):
                return False
        return True

    def run(self, payload: dict) -> dict[str, Any]:
        strategy_key = str(payload.get("strategy_key") or "").strip()
        if not strategy_key:
            raise ConflictError("Walk-forward 必须明确指定策略 key。")
        try:
            self.evaluator.validate_strategy(strategy_key)
        except ValueError as exc:
            raise ConflictError(str(exc)) from exc

        # A request-level market state is a present-day/manual label, not a
        # historical point-in-time observation. Applying it to every bar would
        # leak one regime across the entire validation window. Until dated
        # market-state snapshots are wired into the research data layer,
        # walk-forward uses the neutral baseline only.
        requested_market_state = str(payload.get("market_state") or "neutral").lower()
        if requested_market_state != "neutral":
            raise ConflictError(
                "Walk-forward 暂不接受请求级静态市场状态；"
                "逐交易日 PIT 市场状态数据源尚未接入，当前仅允许 neutral 基线。"
            )

        symbol = str(payload.get("symbol", "000001"))
        mutable_bars = self.backtest._load_bars(
            symbol, payload.get("start_date"), payload.get("end_date")
        )
        config = WalkForwardConfig(
            folds=3,
            min_train_bars=756,
            test_bars=756,
            holdout_bars=756,
            max_parameter_trials=5,
        )
        minimum_total = config.min_train_bars + config.folds * config.test_bars + config.holdout_bars
        if len(mutable_bars) < minimum_total:
            raise ConflictError(
                f"Walk-forward 至少需要 {minimum_total} 根真实日线（训练、3折样本外和最终 holdout），"
                f"当前只有 {len(mutable_bars)} 根；不会降低 756 根单次回测门槛。"
            )

        rows, missing_ingestion = _snapshot_bar_rows(mutable_bars)
        if missing_ingestion:
            raise ConflictError(
                f"完整行情区间有 {missing_ingestion} 根日线缺少入库时间，无法证明点时来源。"
            )
        if any(
            row["source_provider"] == "unknown"
            or row["upstream_provider"] == "unknown"
            or row["adjustment_basis"] != "raw"
            for row in rows
        ):
            raise ConflictError("完整行情区间存在未知来源或非 Raw 价格口径，拒绝 Walk-forward。")
        snapshot_payload = {
            "normalization_version": NORMALIZATION_VERSION,
            "symbol": symbol,
            "bars": rows,
        }
        snapshot_json = json.dumps(
            snapshot_payload, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        )
        snapshot_sha = sha256(snapshot_json.encode("utf-8")).hexdigest()
        providers = sorted({row["source_provider"] for row in rows})
        upstream = sorted({row["upstream_provider"] for row in rows})
        snapshot, _ = self.uow.research_data_snapshots.create_if_absent(
            snapshot_sha256=snapshot_sha,
            symbol=symbol,
            source_provider=providers[0] if len(providers) == 1 else "mixed",
            upstream_providers_json=json.dumps(upstream, ensure_ascii=False),
            start_date=mutable_bars[0].trade_date,
            end_date=mutable_bars[-1].trade_date,
            bar_count=len(rows),
            normalization_version=NORMALIZATION_VERSION,
            missing_ingestion_timestamp_count=missing_ingestion,
            bars_json=snapshot_json,
        )
        sealed_bars = _bars_from_snapshot(snapshot.bars_json, snapshot.snapshot_sha256)
        if len(sealed_bars) != len(mutable_bars):
            raise ConflictError("完整行情快照回放数量不一致，拒绝 Walk-forward。")

        base_payload = {
            key: value for key, value in payload.items()
            if key not in {"name", "type", "strategy_params"}
        }
        training_job_ids: list[int] = []
        evaluation_job_ids: list[int] = []
        selection_call = 0
        evaluation_call = 0
        threshold_candidates = (50.0, 55.0, 60.0, 65.0, 70.0)

        def select_parameters(train_bars: Sequence[Any], max_trials: int):
            nonlocal selection_call
            selection_call += 1
            label = "final-development" if selection_call == 4 else f"fold-{selection_call}"
            candidates = threshold_candidates[:max_trials]
            scored: list[tuple[float, dict[str, float]]] = []
            for trial, threshold in enumerate(candidates, start=1):
                job = self.backtest.run(
                    {
                        **base_payload,
                        "name": f"wf-{strategy_key}-{label}-train-{trial}",
                        "type": "strategy",
                        "strategy_params": {"hit_threshold": threshold},
                    },
                    bars_override=list(train_bars),
                )
                training_job_ids.append(job.id)
                report = self.backtest.report(job.id)
                if report is None:
                    raise ConflictError(f"训练回测任务 {job.id} 缺少持久化报告。")
                metrics = loads_json(report.metrics_json, default={})
                provenance = metrics.get("research_provenance") or {}
                if provenance.get("provenance_complete") is not True:
                    raise ConflictError(
                        f"训练回测任务 {job.id} 的行情来源证明不完整，停止参数选择。"
                    )
                if metrics.get("execution_constraints_verified") is not True:
                    raise ConflictError(
                        f"训练回测任务 {job.id} 的执行限制证据不完整，停止参数选择。"
                    )
                score = float(metrics["sharpe"]) - float(metrics["max_drawdown"])
                scored.append((score, {"hit_threshold": threshold}))
            if not scored:
                raise ConflictError("参数搜索没有产生可评估的候选参数。")
            scored.sort(key=lambda item: item[0], reverse=True)
            return scored[0][1], len(candidates)

        def evaluate(parameters: Mapping[str, Any], evaluation_bars: Sequence[Any]):
            nonlocal evaluation_call
            evaluation_call += 1
            label = f"fold-{evaluation_call}-oos" if evaluation_call <= 3 else "sealed-holdout"
            job = self.backtest.run(
                {
                    **base_payload,
                    "name": f"wf-{strategy_key}-{label}",
                    "type": "strategy",
                    "strategy_params": dict(parameters),
                },
                bars_override=list(evaluation_bars),
            )
            evaluation_job_ids.append(job.id)
            report = self.backtest.report(job.id)
            if report is None:
                raise ConflictError(f"样本外回测任务 {job.id} 缺少持久化报告。")
            metrics = loads_json(report.metrics_json, default={})
            provenance = metrics.get("research_provenance") or {}
            if provenance.get("provenance_complete") is not True:
                raise ConflictError(
                    f"样本外回测任务 {job.id} 的行情来源证明不完整，拒绝验证晋级。"
                )
            metrics["backtest_job_id"] = job.id
            return metrics

        report = run_walk_forward_validation(
            sealed_bars,
            config=config,
            select_parameters=select_parameters,
            evaluate=evaluate,
            promotion_check=self._promotion_check,
            source_snapshot_sha256=snapshot.snapshot_sha256,
            code_commit_sha=settings.build_commit_sha,
            strategy_version=f"{strategy_key}:{self.evaluator.version}",
            cost_model_version=COST_MODEL_VERSION,
        )
        report["strategy_key"] = strategy_key
        report["symbol"] = symbol
        report["source_snapshot_id"] = snapshot.id
        report["training_backtest_job_ids"] = training_job_ids
        report["oos_backtest_job_ids"] = evaluation_job_ids
        report["promotion_thresholds"] = {
            "annual_return_must_exceed_benchmark": True,
            "minimum_sharpe": 1.0,
            "maximum_drawdown": 0.25,
            "minimum_calmar": 0.8,
            "minimum_profit_loss_ratio": 1.0,
        }
        return report
