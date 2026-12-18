"""Recommendation engine.

Fuses the screener candidate pool with multi-strategy signals, market state
and risk penalties into an explainable A/B/C/D recommendation.

Scoring follows the deterministic ranking policy:
    total_score = clip(quant_score - risk_score, 0, 100)

The LLM may provide explanation and counter-arguments, but never changes
recommendation levels or ranking.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from statistics import mean

from stock_common.clock import trading_day, utcnow
from stock_common.json_utils import dumps_json, loads_json_list
from stock_config.settings import settings
from stock_db.models import RecommendationResult, RecommendationRun, RecommendationSnapshot, StrategyRun, StrategySignal
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit
from recommendation_core.llm_explainer import get_llm_explainer
from strategy_core.promotion import has_promoted_hit
from strategy_core.strategy_engine import StrategyRegistry
from recommendation_core.data_quality import average_daily_range_pct, daily_history_quality_issue, quote_quality_issue

#: Recommendation level thresholds on the total score.
LEVEL_THRESHOLDS: tuple[tuple[str, float], ...] = (("A", 78.0), ("B", 63.0), ("C", 48.0))

#: Risk score is capped so a pathological tag list cannot zero out a signal.
MAX_RISK_SCORE = 60.0


def _calculate_total_score(quant_score: float, risk_score: float) -> float:
    """Deterministic ranking score; LLM output is explanatory only."""
    return round(_clip(quant_score - risk_score, 0.0, 100.0), 2)


def _to_level(score: float) -> str:
    for level, threshold in LEVEL_THRESHOLDS:
        if score >= threshold:
            return level
    return "D"


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _risk_from_tags(tags: list[str], market_state: str) -> tuple[float, list[str]]:
    reasons: list[str] = []
    score = 0.0
    if "high_volatility" in tags:
        score += 12.0
        reasons.append("波动风险偏高")
    if "low_liquidity" in tags:
        score += 10.0
        reasons.append("流动性不足")
    if "weak_volume" in tags:
        score += 6.0
        reasons.append("成交量支撑偏弱")
    if "market_state_conflict" in tags:
        score += 8.0
        reasons.append("当前市场状态与战法冲突")
    if "missing_daily_history" in tags:
        score += 10.0
        reasons.append("缺少足够的历史日线数据")
    if "liquidity_conflict" in tags:
        score += 6.0
        reasons.append("战法类型与流动性条件冲突")
    if market_state == "weak":
        score += 6.0
    elif market_state == "panic":
        score += 12.0
    elif market_state == "neutral":
        score += 2.0
    return min(score, MAX_RISK_SCORE), reasons


class RecommendationService:
    """Builds ranked, explainable recommendations from one coherent snapshot."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.registry = StrategyRegistry()
        self.provider = settings.effective_market_data_provider

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _enabled_strategy_keys(self) -> list[str]:
        # No implicit fallback: only explicitly enabled + validation-passed
        # definitions may influence recommendation scoring.
        return self.uow.strategy_definitions.enabled_keys()

    def _bars_by_symbol(self, symbols: list[str], limit: int = 60) -> dict[str, list[dict]]:
        result: dict[str, list[dict]] = {}
        for symbol in symbols:
            bars = self.uow.daily_bars.recent(symbol, self.provider, limit=limit)
            bars.reverse()
            result[symbol] = [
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
            ]
        return result

    def _action_suggestion(self, level: str, market_state: str, risk_score: float) -> str:
        if level == "A" and risk_score <= 20:
            return "execute"
        if level == "A":
            return "execute_with_caution"
        if level == "B" and market_state in {"bullish", "neutral"}:
            return "watch_breakout"
        if level == "B":
            return "observe"
        if level == "C":
            return "research"
        return "avoid"

    # ------------------------------------------------------------------
    # run
    # ------------------------------------------------------------------
    @dataclass
    class RunMeta:
        llm_provider: str
        llm_degraded_count: int
        candidates: int = 0

    def run(
        self,
        market_state: str = "neutral",
        llm_enabled: bool = False,
        llm_provider: str | None = None,
    ) -> tuple[RecommendationRun, "RecommendationService.RunMeta"]:
        run = RecommendationRun(status="completed", market_state=market_state)
        self.uow.session.add(run)
        self.uow.flush()

        llm = get_llm_explainer(llm_provider) if llm_enabled else None
        llm_name = llm.provider_name if llm else "disabled"
        llm_degraded_count = 0

        screener_run = self.uow.screener_runs.latest_for_provider(self.provider)
        candidates = (
            self.uow.screener_candidates.for_run(screener_run.id, limit=200)
            if screener_run is not None
            else []
        )

        # Keep one candidate per symbol, preferring the strongest score.
        unique: dict[str, object] = {}
        for candidate in candidates:
            symbol = (candidate.symbol or "").strip()
            if not symbol:
                continue
            current = unique.get(symbol)
            if current is None:
                unique[symbol] = candidate
                continue
            if candidate.base_score > current.base_score:
                candidate.risk_hints = dumps_json(
                    sorted(set(loads_json_list(candidate.risk_hints) + loads_json_list(current.risk_hints)))
                )
                unique[symbol] = candidate
            else:
                current.risk_hints = dumps_json(
                    sorted(set(loads_json_list(current.risk_hints) + loads_json_list(candidate.risk_hints)))
                )

        if not unique:
            run.status = "empty"
            write_audit(
                self.uow.audit_logs,
                action="recommendation.run",
                detail=(
                    f"run_id={run.id}; market_state={market_state}; "
                    f"llm_enabled={llm_enabled}; llm_provider={llm_name}; items=0"
                ),
            )
            self.uow.commit()
            self.uow.refresh(run)
            return run, RecommendationService.RunMeta(llm_name, llm_degraded_count, 0)

        symbols = list(unique.keys())
        latest_quotes = self.uow.realtime_quotes.latest_by_symbol(symbols, self.provider)
        quote_rejections = {
            symbol: issue
            for symbol in symbols if symbol in latest_quotes
            if (issue := quote_quality_issue(latest_quotes[symbol])) is not None
        }
        symbols = [symbol for symbol in symbols if symbol in latest_quotes and symbol not in quote_rejections]
        if not symbols:
            run.status = "empty"
            write_audit(
                self.uow.audit_logs,
                action="recommendation.run",
                detail=f"run_id={run.id}; market_state={market_state}; no_current_provider_quotes=true",
            )
            self.uow.commit()
            self.uow.refresh(run)
            return run, RecommendationService.RunMeta(llm_name, llm_degraded_count, 0)

        bars_by_symbol = self._bars_by_symbol(symbols)
        history_rejections = {
            symbol: issue
            for symbol in symbols
            if (issue := daily_history_quality_issue(bars_by_symbol.get(symbol, []))) is not None
        }
        symbols = [symbol for symbol in symbols if symbol not in history_rejections]
        if not symbols:
            run.status = "empty"
            write_audit(
                self.uow.audit_logs,
                action="recommendation.run",
                detail=(
                    f"run_id={run.id}; market_state={market_state}; "
                    f"excluded_stale_or_invalid_quotes={len(quote_rejections)}; "
                    f"excluded_daily_history={len(history_rejections)}"
                ),
            )
            self.uow.commit()
            self.uow.refresh(run)
            return run, RecommendationService.RunMeta(llm_name, llm_degraded_count, 0)
        enabled_keys = self._enabled_strategy_keys()

        strategy_run = StrategyRun(scope="batch", symbol="", status="completed")
        self.uow.session.add(strategy_run)
        self.uow.flush()

        grouped_signals: dict[str, list[StrategySignal]] = defaultdict(list)
        for symbol in symbols:
            quote = latest_quotes[symbol]
            context = {
                "market_state": market_state,
                "quote": {
                    "price": quote.price,
                    "change_pct": quote.change_pct,
                    "volume": quote.volume,
                    "amount": quote.amount,
                    "high": quote.price,
                    "low": quote.price,
                    "open": quote.price,
                },
                "daily_bars": bars_by_symbol.get(symbol, []),
            }
            for output in self.registry.evaluate(symbol=symbol, strategy_keys=enabled_keys, context=context):
                row = StrategySignal(
                    strategy_run_id=strategy_run.id,
                    symbol=symbol,
                    strategy_key=output.strategy_key,
                    hit=output.hit,
                    score=output.score,
                    confidence=output.confidence,
                    reasons=dumps_json(output.reasons),
                    risk_tags=dumps_json(output.risk_tags),
                    feature_snapshot=dumps_json(output.feature_snapshot),
                    market_fit_score=output.market_fit_score,
                    conflict_tags=dumps_json(output.conflict_tags),
                    created_at=utcnow(),
                )
                self.uow.session.add(row)
                grouped_signals[symbol].append(row)

        rows: list[RecommendationResult] = []
        for symbol in symbols:
            candidate = unique[symbol]
            signals = grouped_signals.get(symbol, [])
            hit_signals = [signal for signal in signals if signal.hit]
            promoted_keys = set(enabled_keys)
            hit_keys = {signal.strategy_key for signal in hit_signals}
            # Candidates without a hit from a promoted strategy are not ranked
            # or assigned a recommendation score; they remain outside the list.
            if not has_promoted_hit(hit_keys, promoted_keys):
                continue

            signal_risks: list[str] = []
            conflict_tags: list[str] = []
            for signal in hit_signals:
                signal_risks.extend(loads_json_list(signal.risk_tags))
                conflict_tags.extend(loads_json_list(signal.conflict_tags))
            total_risk_tags = sorted(set(loads_json_list(candidate.risk_hints) + signal_risks + conflict_tags))
            latest_daily_range = average_daily_range_pct(bars_by_symbol.get(symbol, []), period=10)
            total_risk_tags = [tag for tag in total_risk_tags if not tag.startswith("volatility_")]
            if latest_daily_range is not None:
                total_risk_tags.append("volatility_{:.2f}".format(latest_daily_range))
            total_risk_tags = sorted(set(total_risk_tags))

            strategy_strength = mean([signal.score for signal in hit_signals]) if hit_signals else 0.0
            avg_market_fit = mean([signal.market_fit_score for signal in hit_signals]) if hit_signals else 0.0
            resonance_score = _clip(
                len(hit_signals) * 8.0 + strategy_strength * 0.4 + avg_market_fit * 20.0, 0.0, 100.0
            )
            quant_score = round(
                _clip(candidate.base_score * 0.45 + strategy_strength * 0.35 + resonance_score * 0.2, 0.0, 100.0),
                2,
            )
            sorted_hits = sorted(hit_signals, key=lambda item: item.score, reverse=True)
            hit_keys = [signal.strategy_key for signal in sorted_hits][:8]

            risk_score_value, risk_notes = _risk_from_tags(total_risk_tags, market_state)
            risk_score = round(risk_score_value, 2)

            llm_adj = 0.0
            llm_explanation = ""
            llm_counter_args: list[str] = []
            if llm is not None:
                llm_result = llm.explain(
                    symbol=symbol,
                    market_state=market_state,
                    quant_score=quant_score,
                    risk_score=risk_score,
                    hit_strategies=hit_keys,
                    risk_tags=total_risk_tags,
                )
                llm_adj = llm_result.adjustment
                llm_explanation = llm_result.explanation
                llm_counter_args = llm_result.counter_arguments
                if llm_result.degraded:
                    llm_degraded_count += 1

            # Keep the model's proposed adjustment for audit visibility only;
            # it must never alter deterministic recommendation ranking.
            total = _calculate_total_score(quant_score, risk_score)
            level = _to_level(total)

            reasons = [
                f"候选基础分={round(candidate.base_score, 2)}",
                f"战法命中={len(hit_signals)}",
                f"市场状态={market_state}",
                f"共振分={round(resonance_score, 2)}",
            ]
            counter_arguments = llm_counter_args + risk_notes
            if not counter_arguments and level in {"C", "D"}:
                counter_arguments.append("信号强度不足")

            row = RecommendationResult(
                recommendation_run_id=run.id,
                symbol=symbol,
                final_rank=0,
                recommendation_level=level,
                total_score=total,
                quant_score=quant_score,
                risk_score=risk_score,
                llm_score_adjustment=llm_adj,
                hit_strategies=dumps_json(hit_keys),
                reasons=dumps_json(reasons),
                llm_explanation=llm_explanation,
                counter_arguments=dumps_json(counter_arguments),
                risk_tags=dumps_json(total_risk_tags),
                action_suggestion=self._action_suggestion(level, market_state, risk_score),
                confidence_level=round(
                    _clip(
                        0.25 + quant_score / 130.0 - risk_score / 250.0 + len(hit_signals) * 0.02,
                        0.05,
                        0.98,
                    ),
                    2,
                ),
                created_at=utcnow(),
            )
            rows.append(row)

        rows.sort(key=lambda item: item.total_score, reverse=True)
        if not rows:
            run.status = "empty"
        trade_date = trading_day()
        for index, row in enumerate(rows, start=1):
            row.final_rank = index
            self.uow.session.add(row)
            self.uow.session.add(
                RecommendationSnapshot(
                    recommendation_run_id=run.id,
                    symbol=row.symbol,
                    trade_date=trade_date,
                    recommendation_level=row.recommendation_level,
                    total_score=row.total_score,
                    snapshot_json=dumps_json(
                        {
                            "hit_strategies": json.loads(row.hit_strategies),
                            "reasons": json.loads(row.reasons),
                            "risk_tags": json.loads(row.risk_tags),
                            "action_suggestion": row.action_suggestion,
                            "market_state": market_state,
                        }
                    ),
                )
            )
            hit_keys = json.loads(row.hit_strategies)
            self.uow.replay_records.append(
                symbol=row.symbol,
                strategy_key=hit_keys[0] if hit_keys else "",
                recommendation_level=row.recommendation_level,
                source_type="recommendation",
                payload={
                    "recommendation_run_id": run.id,
                    "final_rank": row.final_rank,
                    "total_score": row.total_score,
                    "action_suggestion": row.action_suggestion,
                    "risk_score": row.risk_score,
                    "confidence_level": row.confidence_level,
                    "market_state": market_state,
                    "is_paper": False,
                    "is_live": False,
                },
                trade_date=trade_date,
            )

        write_audit(
            self.uow.audit_logs,
            action="recommendation.run",
            detail=(
                f"run_id={run.id}; strategy_run_id={strategy_run.id}; "
                f"market_state={market_state}; llm_enabled={llm_enabled}; "
                f"llm_provider={llm_name}; llm_degraded={llm_degraded_count}; items={len(rows)}"
            ),
        )
        self.uow.commit()
        self.uow.refresh(run)
        return run, RecommendationService.RunMeta(llm_name, llm_degraded_count, len(rows))

    def latest(self) -> list[RecommendationResult]:
        run = self.uow.recommendation_runs.latest()
        if run is None:
            return []
        return self.uow.recommendations.for_run(run.id)

    def history_for_symbol(self, symbol: str, limit: int = 50) -> list[RecommendationSnapshot]:
        return self.uow.recommendation_snapshots.for_symbol(symbol, limit=limit)
