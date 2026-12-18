"""Preference-aware multi-profile stock recommendations.

Profiles are deliberately separate from the legacy single blended ranking.
They reuse the strategy registry but apply different strategy mixes, horizons,
risk penalties and data-quality gates. Profiles requiring unavailable feeds are
reported as unavailable rather than receiving synthetic scores.
"""
from __future__ import annotations

import math
from statistics import mean
from typing import Any

from stock_common.json_utils import loads_json_list
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork
from strategy_core.strategy_engine import StrategyRegistry
from recommendation_core.data_quality import average_daily_range_pct, daily_history_quality_issue, quote_quality_issue

LOW_VOL_MAX_DAILY_RANGE_10D_PCT = 3.0
LOW_VOL_MIN_AVERAGE_AMOUNT_20D = 20_000_000.0
BREAKOUT_MIN_VOLUME_OR_AMOUNT_RATIO = 1.2
PROFILE_MIN_QUALIFIED_SCORE = 60.0
PROFILE_MIN_CANDIDATES = 2
PROFILE_HARD_DAILY_RANGE_PCT = 7.5

PROFILE_CORE_HITS: dict[str, set[str]] = {
    "tech_growth_trend": {"ma_bullish_align", "ma_expand", "platform_breakout"},
    "trend_pullback": {"low_volume_pullback", "vwap_reversion", "macd_second_cross"},
    "volume_breakout": {"platform_breakout", "volume_breakout", "n_shape_breakout"},
    "low_vol_defensive": {"ma_bullish_align", "low_volume_pullback", "vwap_reversion"},
    "selective_swing": {"dragon_return", "low_volume_pullback", "platform_breakout", "macd_second_cross"},
}

PROFILE_ELIGIBILITY_NOTES = {
    "trend_pullback": "准入条件：至少命中一项回踩/修复核心战法，且现价不低于20日均线。",
    "volume_breakout": "准入条件：至少命中一项突破核心战法；最新价须突破近20日压力位，且量比或成交额比至少达到1.2。",
    "low_vol_defensive": "准入条件：至少命中一项趋势核心战法；近10日平均日振幅不高于3.0%，近20日平均成交额不低于2000万元。",
    "selective_swing": "准入条件：至少命中一项波段核心战法；未命中核心战法的标的不进入榜单。",
}


def _profile_score_issue(score: float, threshold: float = PROFILE_MIN_QUALIFIED_SCORE) -> str | None:
    if not math.isfinite(score) or score < threshold:
        return f"综合评分低于{threshold:.0f}分准入线"
    return None


def _profile_minimum_candidate_issue(
    qualified_count: int, minimum: int = PROFILE_MIN_CANDIDATES
) -> str | None:
    if qualified_count < minimum:
        return f"合格标的仅{qualified_count}只，少于最低要求{minimum}只，暂不生成推荐"
    return None


def _profile_hard_risk_issue(
    return_5d: float,
    return_20d: float,
    distance_ma20: float,
    daily_range_10d_pct: float | None,
) -> str | None:
    if return_5d > 20.0 or return_20d > 45.0 or distance_ma20 > 20.0:
        return "短期急涨或价格偏离MA20超过硬阈值，强制降级为观察"
    if daily_range_10d_pct is not None and daily_range_10d_pct > PROFILE_HARD_DAILY_RANGE_PCT:
        return f"近10日平均日振幅超过{PROFILE_HARD_DAILY_RANGE_PCT:.1f}%，强制降级为观察"
    return None


def _average_amount(bars: list[object], period: int = 20) -> float | None:
    amounts: list[float] = []
    for bar in bars:
        value = bar.get("amount") if isinstance(bar, dict) else getattr(bar, "amount", None)
        try:
            amount = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(amount) and amount > 0:
            amounts.append(amount)
    if len(amounts) < period:
        return None
    return mean(amounts[-period:])


def _profile_gate_issue(
    profile_key: str,
    hit_strategy_keys: set[str],
    features: dict[str, Any],
    daily_range_10d_pct: float | None,
    average_amount_20d: float | None,
) -> str | None:
    required_hits = PROFILE_CORE_HITS.get(profile_key, set())
    if required_hits and not (required_hits & hit_strategy_keys):
        return "未命中该方案的核心战法"
    if profile_key == "trend_pullback":
        if float(features.get("price_vs_ma20_pct", -1.0)) < 0:
            return "现价低于20日均线，趋势支撑条件不成立"
        if "momentum_5d" not in features or float(features["momentum_5d"]) >= 0:
            return "近5日未出现回撤，不能标记为缩量回踩"
        if (
            float(features.get("change_pct", 0.0)) <= -3.0
            and float(features.get("vol_ratio", 0.0)) >= 1.2
        ):
            return "放量下跌，存在破位风险，不按回踩机会处理"
        if "vol_ratio" not in features or float(features["vol_ratio"]) > 1.0:
            return "回撤期间量能未收缩，不满足缩量回踩"
        if (
            "pullback_ma10_distance_pct" not in features
            or float(features["pullback_ma10_distance_pct"]) > 3.0
        ):
            return "价格未回到10日均线附近，回踩位置未确认"
    if profile_key == "volume_breakout":
        if float(features.get("breakout_pct", 0.0)) <= 0:
            return "未有效突破近20个交易日压力位"
        if max(float(features.get("vol_ratio", 0.0)), float(features.get("amount_ratio", 0.0))) < BREAKOUT_MIN_VOLUME_OR_AMOUNT_RATIO:
            return "量比和成交额比均未达到1.2，缺少放量确认"
    if profile_key == "low_vol_defensive":
        if daily_range_10d_pct is None or daily_range_10d_pct > LOW_VOL_MAX_DAILY_RANGE_10D_PCT:
            return "近10日平均日振幅缺失或超过3.0%"
        if average_amount_20d is None or average_amount_20d < LOW_VOL_MIN_AVERAGE_AMOUNT_20D:
            return "近20日平均成交额缺失或低于2000万元"
    return None


def _merge_risk_tags(
    candidate_tags: list[str],
    signal_tags: list[str],
    daily_range_10d_pct: float | None,
) -> list[str]:
    # A cached volatility_X tag belongs to the old screener snapshot. Replace
    # it with the value recomputed from the current ordered daily-bar snapshot.
    tags = {tag for tag in candidate_tags if not tag.startswith("volatility_")}
    tags.update(signal_tags)
    if daily_range_10d_pct is not None:
        tags.add("volatility_{:.2f}".format(daily_range_10d_pct))
    return sorted(tags)


PROFILE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "tech_growth_trend",
        "name": "科技趋势成长",
        "horizon": "1–6个月",
        "risk": "中高",
        "description": "优先趋势结构完整、均线改善、成交额配合的成长标的；回避短期过热。",
        "strategy_weights": {
            "platform_breakout": 1.2, "ma_bullish_align": 1.2,
            "ma_expand": 1.1, "low_volume_pullback": 1.1,
            "amount_expand": 0.8, "macd_second_cross": 0.7,
        },
        "base_weight": 0.18,
        "surge_sensitivity": 1.0,
    },
    {
        "key": "trend_pullback",
        "name": "趋势回踩低吸",
        "horizon": "2–8周",
        "risk": "中",
        "description": "在中期趋势未破坏时寻找缩量回踩、指标修复和支撑附近的介入机会。",
        "strategy_weights": {
            "low_volume_pullback": 1.4, "vwap_reversion": 0.8,
            "macd_second_cross": 1.0, "ma_bullish_align": 1.0,
            "ma_expand": 0.7,
        },
        "base_weight": 0.12,
        "surge_sensitivity": 1.15,
    },
    {
        "key": "volume_breakout",
        "name": "放量突破进攻",
        "horizon": "1–4周",
        "risk": "高",
        "description": "捕捉平台突破和量价扩张；对放量过热、短期急涨设置更严格扣分。",
        "strategy_weights": {
            "platform_breakout": 1.2, "volume_breakout": 1.2,
            "n_shape_breakout": 1.0, "amount_expand": 1.0,
            "ma_bullish_align": 0.5,
        },
        "base_weight": 0.15,
        "surge_sensitivity": 1.35,
    },
    {
        "key": "low_vol_defensive",
        "name": "低波动稳健观察",
        "horizon": "1–6个月",
        "risk": "中低",
        "description": "优先趋势稳定、回撤压力较小和流动性合格的标的；弱市提高防守要求。",
        "strategy_weights": {
            "ma_bullish_align": 1.1, "low_volume_pullback": 1.2,
            "vwap_reversion": 1.0, "ma_expand": 0.7,
        },
        "base_weight": 0.10,
        "surge_sensitivity": 1.2,
    },
    {
        "key": "selective_swing",
        "name": "精选波段机会",
        "horizon": "2–6周",
        "risk": "中高",
        "description": "兼顾趋势延续与短期结构修复，不采用打板接力逻辑，不追逐连续急涨。",
        "strategy_weights": {
            "dragon_return": 0.7, "low_volume_pullback": 1.2,
            "platform_breakout": 0.8, "macd_second_cross": 0.8,
            "amount_expand": 0.6,
        },
        "base_weight": 0.12,
        "surge_sensitivity": 1.25,
    },
)

UNAVAILABLE_PROFILES: tuple[dict[str, Any], ...] = (
    {
        "key": "sector_rotation",
        "name": "行业轮动与资金流向",
        "horizon": "1–3个月",
        "risk": "中高",
        "description": "需要可靠的行业成分、行业指数和连续资金流向数据。",
        "required_data": ["行业指数与成分映射", "行业相对强度", "连续行业资金流"],
    },
    {
        "key": "event_driven",
        "name": "事件驱动与基本面改善",
        "horizon": "1–3个月",
        "risk": "中高",
        "description": "需要可追溯的公告、业绩、订单和回购事件数据。",
        "required_data": ["公告事件", "业绩与财务指标", "订单/回购等事件证据"],
    },
)


def _pct_change(current: float, previous: float) -> float:
    return (current / previous - 1.0) * 100.0 if previous > 0 else 0.0


def _surge_penalty(return_5d: float, return_20d: float, distance_ma20: float, sensitivity: float) -> tuple[float, list[str]]:
    penalty = 0.0
    notes: list[str] = []
    if return_5d > 12.0:
        penalty += min(12.0, (return_5d - 12.0) * 0.8 + 2.0)
        notes.append(f"近5日涨幅{return_5d:.1f}%，短期过热")
    if return_20d > 25.0:
        penalty += min(16.0, (return_20d - 25.0) * 0.35 + 3.0)
        notes.append(f"近20日涨幅{return_20d:.1f}%，避免追高")
    if distance_ma20 > 12.0:
        penalty += min(10.0, (distance_ma20 - 12.0) * 0.5 + 2.0)
        notes.append(f"价格高于MA20约{distance_ma20:.1f}%，乖离偏大")
    return min(30.0, penalty * sensitivity), notes


class RecommendationProfileService:
    """Build independent ranked lists from the latest real screener snapshot."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.registry = StrategyRegistry()
        self.provider = settings.effective_market_data_provider

    def _enabled_keys(self) -> list[str]:
        # Profile scoring follows the same explicit validation-promotion gate.
        return self.uow.strategy_definitions.enabled_keys()

    def run(self, market_state: str = "neutral", limit: int = 8) -> dict[str, Any]:
        screener_run = self.uow.screener_runs.latest_for_provider(self.provider)
        if screener_run is None:
            return self._empty_result("尚无候选池，请先运行数据同步和候选筛选。", market_state)

        candidates = self.uow.screener_candidates.for_run(screener_run.id, limit=200)
        unique: dict[str, Any] = {}
        for candidate in candidates:
            if candidate.symbol and candidate.symbol not in unique:
                unique[candidate.symbol] = candidate
        symbols = list(unique)
        quotes = self.uow.realtime_quotes.latest_by_symbol(symbols, self.provider)
        quote_rejections = {
            symbol: issue
            for symbol in symbols if symbol in quotes
            if (issue := quote_quality_issue(quotes[symbol])) is not None
        }
        symbols = [symbol for symbol in symbols if symbol in quotes and symbol not in quote_rejections]
        names = self.uow.stock_master.names_by_symbols(symbols)
        # Exclude explicitly tagged ST / *ST names. Sector and market-cap fields
        # are not present in StockMaster yet, so those preferences are disclosed
        # as unverified instead of guessed from a ticker or company name.
        symbols = [symbol for symbol in symbols if not names.get(symbol, '').strip().upper().startswith(('ST', '*ST'))]
        enabled = set(self._enabled_keys())
        profile_keys = sorted({
            key for profile in PROFILE_SPECS for key in profile["strategy_weights"]
            if key in enabled
        })
        prepared: dict[str, dict[str, Any]] = {}
        history_rejections: dict[str, str] = {}
        for symbol in symbols:
            quote = quotes[symbol]
            bars = list(reversed(self.uow.daily_bars.recent(symbol, self.provider, limit=60)))
            history_issue = daily_history_quality_issue(bars)
            if history_issue:
                history_rejections[symbol] = history_issue
                continue
            closes = [float(bar.close) for bar in bars]
            if not closes:
                continue
            context = {
                "market_state": market_state,
                "quote": {
                    "price": quote.price, "change_pct": quote.change_pct,
                    "volume": quote.volume, "amount": quote.amount,
                    "high": quote.price, "low": quote.price, "open": quote.price,
                },
                "daily_bars": [
                    {
                        "trade_date": bar.trade_date.isoformat(), "open": bar.open,
                        "high": bar.high, "low": bar.low, "close": bar.close,
                        "volume": bar.volume, "amount": bar.amount,
                    }
                    for bar in bars
                ],
            }
            signals = self.registry.evaluate(symbol, profile_keys, context) if profile_keys else []
            return_5d = _pct_change(closes[-1], closes[-6]) if len(closes) >= 6 else 0.0
            return_20d = _pct_change(closes[-1], closes[-21]) if len(closes) >= 21 else 0.0
            ma20 = mean(closes[-20:]) if len(closes) >= 20 else mean(closes)
            distance_ma20 = (float(quote.price) / ma20 - 1.0) * 100.0 if ma20 > 0 else 0.0
            daily_range_10d_pct = average_daily_range_pct(bars, period=10)
            average_amount_20d = _average_amount(bars, period=20)
            feature_snapshot = next((signal.feature_snapshot for signal in signals if signal.feature_snapshot), {})
            prepared[symbol] = {
                "quote": quote,
                "closes": closes,
                "signals": {signal.strategy_key: signal for signal in signals},
                "return_5d": return_5d,
                "return_20d": return_20d,
                "distance_ma20": distance_ma20,
                "daily_range_10d_pct": daily_range_10d_pct,
                "average_amount_20d": average_amount_20d,
                "feature_snapshot": feature_snapshot,
            }

        profiles: list[dict[str, Any]] = []
        for spec in PROFILE_SPECS:
            if spec["key"] == "tech_growth_trend":
                profiles.append(self._profile_unavailable(
                    spec,
                    "证券主数据尚无可追溯的行业分类和总/流通市值，无法证明候选属于科技行业且市值处于30–300亿元；该方案暂不生成推荐。",
                    required_data=[
                        "带行业标准、行业代码和版本的证券行业分类",
                        "按交易日留存的总市值与流通市值",
                        "历史行业及市值快照，避免用当前分类回看历史",
                    ],
                ))
                continue
            weights = spec["strategy_weights"]
            selected_keys = [key for key in weights if key in enabled]
            if not selected_keys:
                profiles.append(self._profile_unavailable(spec, "该方案依赖的战法当前均未启用。"))
                continue
            scored: list[dict[str, Any]] = []
            excluded_by_gate: dict[str, int] = {}
            for symbol, data in prepared.items():
                quote = data["quote"]
                by_key = data["signals"]
                selected_signals = [by_key[key] for key in selected_keys if key in by_key]
                hit_signals = [signal for signal in selected_signals if signal.hit]
                hit_keys = {signal.strategy_key for signal in hit_signals}
                feature_snapshot = data["feature_snapshot"]
                daily_range_10d_pct = data["daily_range_10d_pct"]
                average_amount_20d = data["average_amount_20d"]
                gate_issue = _profile_gate_issue(
                    spec["key"], hit_keys, feature_snapshot, daily_range_10d_pct, average_amount_20d
                )
                if gate_issue:
                    excluded_by_gate[gate_issue] = excluded_by_gate.get(gate_issue, 0) + 1
                    continue

                # Non-hit heuristics never add points to a strategy ranking.
                hit_weight = sum(weights[signal.strategy_key] for signal in hit_signals)
                strategy_score = (
                    sum(signal.score * weights[signal.strategy_key] for signal in hit_signals)
                    / max(hit_weight, 1e-6)
                )
                base_score = float(unique[symbol].base_score or 0.0)
                raw_score = strategy_score * (1.0 - float(spec["base_weight"])) + base_score * float(spec["base_weight"])

                return_5d = data["return_5d"]
                return_20d = data["return_20d"]
                distance_ma20 = data["distance_ma20"]
                closes = data["closes"]
                # Extreme momentum/volatility is a hard downgrade, not a soft rank penalty.
                hard_risk_issue = _profile_hard_risk_issue(
                    return_5d, return_20d, distance_ma20, daily_range_10d_pct
                )
                if hard_risk_issue:
                    excluded_by_gate[hard_risk_issue] = excluded_by_gate.get(hard_risk_issue, 0) + 1
                    continue
                penalty, surge_notes = _surge_penalty(
                    return_5d, return_20d, distance_ma20, float(spec["surge_sensitivity"])
                )
                risk_tags = _merge_risk_tags(
                    loads_json_list(unique[symbol].risk_hints),
                    [tag for signal in hit_signals for tag in signal.risk_tags],
                    daily_range_10d_pct,
                )
                if daily_range_10d_pct is not None and daily_range_10d_pct > 5.5:
                    penalty += min(12.0, (daily_range_10d_pct - 5.5) * 2.0)
                    risk_tags.append("high_daily_range")
                if float(quote.amount or 0.0) < 20_000_000:
                    penalty += 6.0
                    risk_tags.append("low_turnover")
                if market_state == "panic":
                    penalty += 12.0
                elif market_state == "weak":
                    penalty += 6.0
                elif market_state == "neutral":
                    penalty += 2.0

                score = round(max(0.0, min(100.0, raw_score - penalty)), 2)
                score_issue = _profile_score_issue(
                    score, float(spec.get("minimum_score", PROFILE_MIN_QUALIFIED_SCORE))
                )
                if score_issue:
                    excluded_by_gate[score_issue] = excluded_by_gate.get(score_issue, 0) + 1
                    continue
                reasons: list[str] = []
                for signal in sorted(hit_signals, key=lambda item: item.score, reverse=True)[:3]:
                    reasons.extend(signal.reasons[:1])
                if return_20d <= 25.0 and return_5d <= 12.0:
                    reasons.append("近阶段涨幅未触发系统性追高扣分")
                if len(closes) < 20:
                    reasons.append(f"历史日线仅{len(closes)}根，趋势判断置信度受限")
                reasons.extend(surge_notes[:2])
                if not hit_signals:
                    reasons.append("当前没有命中该方案的核心战法，仅保留观察评分")
                data_quality = "complete"
                confidence = min(0.95, 0.35 + len(closes) / 100.0 + len(hit_signals) * 0.06)
                scored.append({
                    "symbol": symbol, "name": names.get(symbol, ""),
                    "price": round(float(quote.price or 0.0), 3),
                    "change_pct": round(float(quote.change_pct or 0.0), 2),
                    "amount": round(float(quote.amount or 0.0), 2),
                    "score": score, "confidence": round(confidence, 2),
                    "hit_strategies": [
                        {"key": signal.strategy_key, "name": self.registry.get(signal.strategy_key).strategy_name, "score": signal.score}
                        for signal in sorted(hit_signals, key=lambda item: item.score, reverse=True)
                    ],
                    "reasons": reasons[:5],
                    "risk_tags": sorted(set(risk_tags)),
                    "return_5d": round(return_5d, 2),
                    "return_20d": round(return_20d, 2),
                    "distance_ma20_pct": round(distance_ma20, 2),
                    "daily_range_10d_pct": round(daily_range_10d_pct, 2) if daily_range_10d_pct is not None else None,
                    "average_amount_20d": round(average_amount_20d, 2) if average_amount_20d is not None else None,
                    "daily_history": len(closes),
                    "data_quality": data_quality,
                })
            scored.sort(key=lambda item: item["score"], reverse=True)
            qualified_count = len(scored)
            minimum_candidate_count = int(
                spec.get("minimum_candidates", PROFILE_MIN_CANDIDATES)
            )
            minimum_issue = _profile_minimum_candidate_issue(
                qualified_count, minimum_candidate_count
            )
            if minimum_issue:
                profiles.append({
                    "key": spec["key"], "name": spec["name"], "horizon": spec["horizon"],
                    "risk": spec["risk"], "description": spec["description"],
                    "eligibility_note": PROFILE_ELIGIBILITY_NOTES.get(
                        spec["key"], "必须命中该方案的核心战法；未命中不进入榜单。"
                    ),
                    "status": "empty", "candidate_count": 0, "items": [],
                    "qualified_candidate_count": qualified_count,
                    "minimum_candidate_count": minimum_candidate_count,
                    "minimum_score_threshold": float(
                        spec.get("minimum_score", PROFILE_MIN_QUALIFIED_SCORE)
                    ),
                    "notice": minimum_issue,
                    "excluded_count": sum(excluded_by_gate.values()),
                    "exclusion_reasons": [
                        {"reason": reason, "count": count}
                        for reason, count in sorted(excluded_by_gate.items())
                    ],
                    "strategy_keys": selected_keys,
                })
                continue
            for index, item in enumerate(scored[:limit], start=1):
                item["rank"] = index
            profiles.append({
                "key": spec["key"], "name": spec["name"], "horizon": spec["horizon"],
                "risk": spec["risk"], "description": spec["description"],
                "eligibility_note": PROFILE_ELIGIBILITY_NOTES.get(
                    spec["key"], "必须命中该方案的核心战法；未命中不进入榜单。"
                ),
                "status": "ready",
                "candidate_count": qualified_count, "items": scored[:limit],
                "qualified_candidate_count": qualified_count,
                "minimum_candidate_count": minimum_candidate_count,
                "minimum_score_threshold": float(
                    spec.get("minimum_score", PROFILE_MIN_QUALIFIED_SCORE)
                ),
                "excluded_count": sum(excluded_by_gate.values()),
                "exclusion_reasons": [
                    {"reason": reason, "count": count}
                    for reason, count in sorted(excluded_by_gate.items())
                ],
                "strategy_keys": selected_keys,
            })

        profiles.extend(self._profile_unavailable(spec, "当前版本没有接入所需的真实数据源，暂不生成伪推荐。") for spec in UNAVAILABLE_PROFILES)
        return {
            "market_state": market_state,
            "provider": self.provider,
            "screener_run_id": screener_run.id,
            "candidate_count": len(prepared),
            "excluded_data_quality_count": len(quote_rejections) + len(history_rejections),
            "profiles": profiles,
            "notice": "各方案独立评分，不代表历史收益或未来收益。已排除名称以 ST / *ST 开头的证券。科技成长因行业分类及市值时点数据缺失暂不生成推荐；行业轮动和事件驱动在真实数据源接入前不会生成伪推荐。",
        }

    @staticmethod
    def _profile_unavailable(
        spec: dict[str, Any], reason: str, required_data: list[str] | None = None
    ) -> dict[str, Any]:
        return {
            "key": spec["key"], "name": spec["name"], "horizon": spec["horizon"],
            "risk": spec["risk"], "description": spec["description"],
            "eligibility_note": PROFILE_ELIGIBILITY_NOTES.get(spec["key"], ""),
            "status": "unavailable", "candidate_count": 0, "items": [],
            "excluded_count": 0, "exclusion_reasons": [],
            "required_data": required_data if required_data is not None else spec.get("required_data", []),
            "notice": reason,
        }

    @staticmethod
    def _empty_result(notice: str, market_state: str) -> dict[str, Any]:
        return {
            "market_state": market_state, "provider": settings.effective_market_data_provider,
            "screener_run_id": None, "candidate_count": 0, "profiles": [],
            "notice": notice,
        }
