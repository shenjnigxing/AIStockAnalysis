"""Research pipeline orchestration.

One click runs the complete research loop against the configured market data
provider:

    master -> calendar -> realtime -> universe -> daily -> screener
           -> strategies -> recommendation

Every step records its own status, duration and error message, so a partial
failure stays visible instead of being swallowed. A step that cannot run is
marked failed, never faked, and the pipeline reports whether a recommendation
was actually produced.

Design notes:

* the research universe is either the operator watchlist or the most liquid
  names in the realtime snapshot, so daily history is only downloaded for the
  securities that are actually going to be analysed;
* the screener is restricted to that universe, otherwise the recommendation
  would rank securities that have no price history at all;
* the market data provider is never downgraded to the mock fixtures inside
  the pipeline - a demo price must not be mixed with real quotes.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

from data_ingest.data_sync import DataSyncService
from recommendation_core.recommendation import RecommendationService
from screener_core.screener import ScreenerService
from stock_common.clock import trading_day, utcnow
from stock_common.json_utils import dumps_json, loads_json_list
from stock_config.settings import settings
from stock_db.models import ResearchPipelineRun
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit
from strategy_core.strategy_service import StrategyService

logger = logging.getLogger(__name__)

#: Human readable label for every pipeline step.
STEP_LABELS: dict[str, str] = {
    "master": "证券主数据",
    "calendar": "交易日历",
    "realtime": "实时行情",
    "universe": "研究域",
    "daily": "日线行情",
    "screener": "候选池筛选",
    "strategies": "战法评估",
    "recommendation": "推荐生成",
}

#: The order the steps run in.
STEP_ORDER: tuple[str, ...] = (
    "master",
    "calendar",
    "realtime",
    "universe",
    "daily",
    "screener",
    "strategies",
    "recommendation",
)


class PipelineStepError(RuntimeError):
    """Raised inside a step when the step cannot produce a valid result."""


@dataclass
class StepResult:
    """The outcome of a single pipeline step."""

    step: str
    label: str
    status: str
    duration_ms: int = 0
    detail: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "label": self.label,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "detail": self.detail,
            "metrics": self.metrics,
        }


@dataclass
class PipelineReport:
    """The outcome of a full pipeline run."""

    status: str
    market_state: str
    provider: str
    universe: list[str]
    steps: list[StepResult]
    started_at: datetime
    finished_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "market_state": self.market_state,
            "provider": self.provider,
            "universe": list(self.universe),
            "steps": [step.as_dict() for step in self.steps],
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "duration_ms": int((self.finished_at - self.started_at).total_seconds() * 1000),
            "completed_steps": sum(1 for item in self.steps if item.status == "completed"),
            "failed_steps": sum(1 for item in self.steps if item.status == "failed"),
        }


class ResearchPipelineService:
    """Runs the research loop end to end and reports every step."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.sync = DataSyncService(uow)
        self.screener = ScreenerService(uow)
        self.recommendation = RecommendationService(uow)
        self.strategies = StrategyService(uow)
        self.universe: list[str] = []
        self.market_state = "neutral"
        self.llm_enabled = False
        self.top_n = 20
        self.lookback_days = 120
        self.screener_run_id = 0

    # ------------------------------------------------------------------
    # public entry point
    # ------------------------------------------------------------------
    def run(
        self,
        symbols: list[str] | None = None,
        market_state: str = "neutral",
        llm_enabled: bool = False,
        top_n: int = 20,
        lookback_days: int = 120,
    ) -> PipelineReport:
        """Run every step and return a report with one entry per step."""
        started = utcnow()
        steps: list[StepResult] = []
        self.universe = []
        self.market_state = market_state
        self.llm_enabled = llm_enabled
        self.top_n = max(1, min(int(top_n), 200))
        self.lookback_days = max(30, int(lookback_days))

        def step(name: str, action: Callable[[], tuple[str, dict[str, Any]]]) -> bool:
            label = STEP_LABELS.get(name, name)
            begin = time.perf_counter()
            try:
                detail, metrics = action()
            except Exception as exc:
                duration_ms = int((time.perf_counter() - begin) * 1000)
                logger.exception("Research pipeline step failed: %s", name)
                steps.append(
                    StepResult(
                        step=name,
                        label=label,
                        status="failed",
                        duration_ms=duration_ms,
                        detail=f"{type(exc).__name__}: {exc}",
                    )
                )
                return False
            duration_ms = int((time.perf_counter() - begin) * 1000)
            steps.append(
                StepResult(
                    step=name,
                    label=label,
                    status="completed",
                    duration_ms=duration_ms,
                    detail=detail,
                    metrics=metrics,
                )
            )
            return True

        requested = [item.strip().zfill(6) for item in (symbols or []) if item.strip()]

        # 1. securities master
        if not step("master", self._sync_master):
            return self._finish(steps, started, "failed")
        # 2. trading calendar
        step("calendar", self._sync_calendar)
        # 3. realtime snapshot
        if not step("realtime", self._sync_realtime):
            return self._finish(steps, started, "failed")
        # 4. research universe
        step("universe", self._resolve_universe)
        if requested:
            self.universe = requested
        # 5. daily history for the universe
        step("daily", self._sync_daily)
        # 6. candidate pool
        if not step("screener", self._run_screener):
            return self._finish(steps, started, "degraded")
        # 7. strategy evaluation
        step("strategies", self._evaluate_strategies)
        # 8. recommendation
        if not step("recommendation", self._run_recommendation):
            return self._finish(steps, started, "degraded")
        return self._finish(steps, started, "completed")

    # ------------------------------------------------------------------
    # steps
    # ------------------------------------------------------------------
    def _sync_master(self) -> tuple[str, dict[str, Any]]:
        job = self.sync.sync_master(force_full=False)
        if job.status != "completed":
            raise PipelineStepError(job.error_message or "证券主数据同步失败")
        payload = json.loads(job.result_json or "{}")
        return (
            f"同步证券主数据 {payload.get('rows', 0)} 条",
            {
                "job_id": job.id,
                "rows": payload.get("rows", 0),
                "upstream": payload.get(
                    "upstream_provider",
                    self.sync.adapter.upstream_usage.get("master", ""),
                ),
            },
        )

    def _sync_calendar(self) -> tuple[str, dict[str, Any]]:
        end = trading_day()
        start = end - timedelta(days=30)
        job = self.sync.sync_calendar(start_date=start, end_date=end)
        if job.status != "completed":
            raise PipelineStepError(job.error_message or "交易日历同步失败")
        payload = json.loads(job.result_json or "{}")
        return (
            f"同步交易日历 {payload.get('rows', 0)} 天",
            {"job_id": job.id, "rows": payload.get("rows", 0)},
        )

    def _sync_realtime(self) -> tuple[str, dict[str, Any]]:
        job = self.sync.sync_realtime(symbols=None, all_market=True)
        if job.status != "completed":
            raise PipelineStepError(job.error_message or "实时行情同步失败")
        payload = json.loads(job.result_json or "{}")
        return (
            f"同步实时行情 {payload.get('rows', 0)} 条",
            {
                "job_id": job.id,
                "rows": payload.get("rows", 0),
                "upstream": payload.get(
                    "upstream_provider",
                    self.sync.adapter.upstream_usage.get("realtime", ""),
                ),
            },
        )

    def _resolve_universe(self) -> tuple[str, dict[str, Any]]:
        configured = settings.watchlist_symbols
        if configured:
            self.universe = list(configured)
            return (
                f"使用配置的研究域（{len(self.universe)} 只）",
                {"source": "watchlist", "symbols": list(self.universe)},
            )
        provider = settings.effective_market_data_provider
        quotes = self.uow.realtime_quotes.latest_all(provider, limit=2000)
        # The snapshot stores several rows per symbol; keep the newest one.
        latest: dict[str, Any] = {}
        for quote in quotes:
            if quote.symbol not in latest:
                latest[quote.symbol] = quote
        ranked = sorted(
            latest.values(), key=lambda quote: float(quote.amount or 0.0), reverse=True
        )
        limit = max(1, settings.market_data_universe_limit)
        self.universe = [quote.symbol for quote in ranked[:limit]]
        return (
            f"按成交额选取研究域 {len(self.universe)} 只",
            {"source": "turnover", "symbols": list(self.universe)},
        )

    def _sync_daily(self) -> tuple[str, dict[str, Any]]:
        if not self.universe:
            raise PipelineStepError("研究域为空，无法同步日线行情")
        end = trading_day()
        start = end - timedelta(days=self.lookback_days)
        job = self.sync.sync_daily(symbols=list(self.universe), start_date=start, end_date=end)
        if job.status not in {"completed", "partial"}:
            raise PipelineStepError(job.error_message or "日线行情同步失败")
        payload = json.loads(job.result_json or "{}")
        if int(payload.get("rows", 0)) <= 0:
            raise PipelineStepError(
                job.error_message or "日线行情没有成功写入任何记录"
            )
        failed = list(payload.get("failed_symbols") or [])
        detail = (
            f"同步日线 {payload.get('rows', 0)} 行，覆盖 {payload.get('symbols', 0)} 只证券"
        )
        if failed:
            detail += f"，{len(failed)} 只失败"
        return (
            detail,
            {
                "job_id": job.id,
                "rows": payload.get("rows", 0),
                "symbols": payload.get("symbols", 0),
                "failed_symbols": failed,
                "upstream": payload.get(
                    "upstream_provider",
                    self.sync.adapter.upstream_usage.get("daily", ""),
                ),
                "upstream_providers": payload.get("upstream_providers", []),
            },
        )

    def _run_screener(self) -> tuple[str, dict[str, Any]]:
        filters = {"top_n": self.top_n, "include_symbols": list(self.universe)}
        run = self.screener.run(filters=filters, mode="intraday")
        self.screener_run_id = run.id
        candidates = self.uow.screener_candidates.for_run(run.id, limit=self.top_n)
        if not candidates:
            raise PipelineStepError("筛选没有产生任何候选证券")
        return (
            f"生成候选池 {len(candidates)} 只",
            {"run_id": run.id, "candidates": len(candidates)},
        )

    def _evaluate_strategies(self) -> tuple[str, dict[str, Any]]:
        provider = settings.effective_market_data_provider
        candidates = self.uow.screener_candidates.for_run(self.screener_run_id, limit=10)
        items: list[tuple[str, dict]] = []
        for candidate in candidates:
            quotes = self.uow.realtime_quotes.latest_by_symbol([candidate.symbol], provider)
            quote = quotes.get(candidate.symbol)
            if quote is None:
                continue
            bars = self.uow.daily_bars.recent(candidate.symbol, provider, limit=30)
            bars.reverse()
            items.append(
                (
                    candidate.symbol,
                    {
                        "market_state": self.market_state,
                        "quote": {
                            "price": quote.price,
                            "change_pct": quote.change_pct,
                            "volume": quote.volume,
                            "amount": quote.amount,
                            "high": quote.price,
                            "low": quote.price,
                            "open": quote.price,
                        },
                        "daily_bars": [
                            {
                                "trade_date": bar.trade_date.isoformat(),
                                "open": bar.open,
                                "high": bar.high,
                                "low": bar.low,
                                "close": bar.close,
                                "volume": bar.volume,
                                "amount": bar.amount,
                            }
                            for bar in bars
                        ],
                    },
                )
            )
        if not items:
            raise PipelineStepError("没有可评估的候选证券")
        run_id, results = self.strategies.evaluate_batch(items)
        hits = [item for item in results if item.hit]
        by_strategy: dict[str, int] = {}
        for item in hits:
            by_strategy[item.strategy_key] = by_strategy.get(item.strategy_key, 0) + 1
        return (
            f"评估 {len(items)} 只证券，命中 {len(hits)} 个战法信号",
            {
                "run_id": run_id,
                "evaluated": len(items),
                "hits": len(hits),
                "hit_by_strategy": by_strategy,
            },
        )

    def _run_recommendation(self) -> tuple[str, dict[str, Any]]:
        run, meta = self.recommendation.run(
            market_state=self.market_state, llm_enabled=self.llm_enabled
        )
        if run.status not in {"completed", "empty"}:
            raise PipelineStepError("推荐引擎执行失败")
        items = self.recommendation.latest()
        levels: dict[str, int] = {}
        for item in items:
            levels[item.recommendation_level] = levels.get(item.recommendation_level, 0) + 1
        detail = (
            f"生成推荐 {len(items)} 条"
            if items
            else "未生成推荐：暂无通过验证、启用且命中核心战法的策略；不使用未验证战法凑榜。"
        )
        if items:
            top = items[0]
            detail += f"，最高 {top.recommendation_level} 级 {top.symbol}（{top.total_score}）"
        return (
            detail,
            {
                "run_id": run.id,
                "items": len(items),
                "levels": levels,
                "llm_provider": meta.llm_provider,
                "llm_degraded_count": meta.llm_degraded_count,
            },
        )

    # ------------------------------------------------------------------
    # finalisation and history
    # ------------------------------------------------------------------
    def _finish(
        self, steps: list[StepResult], started: datetime, status: str
    ) -> PipelineReport:
        finished = utcnow()
        report = PipelineReport(
            status=status,
            market_state=self.market_state,
            provider=settings.effective_market_data_provider,
            universe=list(self.universe),
            steps=steps,
            started_at=started,
            finished_at=finished,
        )
        payload = report.as_dict()
        self.uow.session.add(
            ResearchPipelineRun(
                status=report.status,
                market_state=report.market_state,
                provider=report.provider,
                universe_json=dumps_json(report.universe),
                steps_json=dumps_json([step.as_dict() for step in steps]),
                duration_ms=payload["duration_ms"],
                started_at=started,
                finished_at=finished,
            )
        )
        write_audit(
            self.uow.audit_logs,
            action="research.pipeline.run",
            detail=(
                f"status={status}; market_state={self.market_state}; "
                f"provider={report.provider}; universe={len(report.universe)}; "
                f"steps={len(steps)}; "
                f"failed={sum(1 for item in steps if item.status == 'failed')}"
            ),
        )
        self.uow.commit()
        return report

    def latest(self) -> dict[str, Any]:
        """The most recent pipeline run, or an empty payload when none ran."""
        row = self.uow.pipeline_runs.latest()
        if row is None:
            return {"items": [], "count": 0, "has_run": False}
        payload = {
            "id": row.id,
            "status": row.status,
            "market_state": row.market_state,
            "provider": row.provider,
            "universe": loads_json_list(row.universe_json),
            "steps": loads_json_list(row.steps_json),
            "duration_ms": row.duration_ms,
            "started_at": row.started_at.isoformat(),
            "finished_at": row.finished_at.isoformat() if row.finished_at else "",
            "created_at": row.created_at.isoformat(),
        }
        return {"items": [payload], "count": 1, "has_run": True}
