"""Preference-aware multi-profile stock recommendations.

Profiles are deliberately separate from the legacy single blended ranking.
They reuse the strategy registry but apply different strategy mixes, horizons,
risk penalties and data-quality gates. Profiles requiring unavailable feeds are
reported as unavailable rather than receiving synthetic scores.
"""
from __future__ import annotations

from statistics import mean
from typing import Any

from stock_common.json_utils import loads_json_list
from stock_config.settings import settings
from stock_db.repositories.unit_of_work import UnitOfWork
from strategy_core.strategy_engine import StrategyRegistry
from recommendation_core.data_quality import daily_history_quality_issue, quote_quality_issue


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
        keys = self.uow.strategy_definitions.enabled_keys()
        if keys:
            return keys
        if self.uow.strategy_definitions.count() > 0:
            return []
        return [item.strategy_key for item in self.registry.list_strategies()]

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
            daily_ranges = [
                (float(bar.high) - float(bar.low)) / float(bar.close) * 100.0
                for bar in bars[-20:] if float(bar.close or 0.0) > 0
            ]
            prepared[symbol] = {
                "quote": quote,
                "closes": closes,
                "signals": {signal.strategy_key: signal for signal in signals},
                "return_5d": return_5d,
                "return_20d": return_20d,
                "distance_ma20": distance_ma20,
                "daily_volatility": mean(daily_ranges) if daily_ranges else 0.0,
            }

        profiles: list[dict[str, Any]] = []
        for spec in PROFILE_SPECS:
            weights = spec["strategy_weights"]
            selected_keys = [key for key in weights if key in enabled]
            if not selected_keys:
                profiles.append(self._profile_unavailable(spec, "该方案依赖的战法当前均未启用。"))
                continue
            scored: list[dict[str, Any]] = []
            total_weight = sum(weights[key] for key in selected_keys)
            for symbol, data in prepared.items():
                quote = data["quote"]
                by_key = data["signals"]
                selected_signals = [by_key[key] for key in selected_keys if key in by_key]
                strategy_score = (
                    sum(by_key[key].score * weights[key] for key in selected_keys if key in by_key)
                    / max(total_weight, 1e-6)
                )
                hit_signals = [signal for signal in selected_signals if signal.hit]
                base_score = float(unique[symbol].base_score or 0.0)
                raw_score = strategy_score * (1.0 - float(spec["base_weight"])) + base_score * float(spec["base_weight"])

                return_5d = data["return_5d"]
                return_20d = data["return_20d"]
                distance_ma20 = data["distance_ma20"]
                daily_volatility = data["daily_volatility"]
                closes = data["closes"]
                # Exclude sharply overheated names instead of only lowering their rank.
                if return_5d > 20.0 or return_20d > 45.0 or distance_ma20 > 20.0:
                    continue
                penalty, surge_notes = _surge_penalty(
                    return_5d, return_20d, distance_ma20, float(spec["surge_sensitivity"])
                )
                risk_tags = sorted({
                    tag for signal in hit_signals for tag in signal.risk_tags
                } | set(loads_json_list(unique[symbol].risk_hints)))
                if daily_volatility > 5.5:
                    penalty += min(12.0, (daily_volatility - 5.5) * 2.0)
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
                    "daily_history": len(closes),
                    "data_quality": data_quality,
                })
            scored.sort(key=lambda item: item["score"], reverse=True)
            for index, item in enumerate(scored[:limit], start=1):
                item["rank"] = index
            profiles.append({
                "key": spec["key"], "name": spec["name"], "horizon": spec["horizon"],
                "risk": spec["risk"], "description": spec["description"],
                "status": "ready" if scored else "empty",
                "candidate_count": len(scored), "items": scored[:limit],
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
            "notice": "各方案独立评分，不代表历史收益或未来收益。已排除名称以 ST / *ST 开头的证券；当前证券主数据缺少行业分类与总/流通市值字段，科技行业属性及30–300亿元市值偏好暂不能可靠过滤。事件驱动和行业轮动在真实数据源接入前不会生成推荐。",
        }

    @staticmethod
    def _profile_unavailable(spec: dict[str, Any], reason: str) -> dict[str, Any]:
        return {
            "key": spec["key"], "name": spec["name"], "horizon": spec["horizon"],
            "risk": spec["risk"], "description": spec["description"],
            "status": "unavailable", "candidate_count": 0, "items": [],
            "required_data": spec.get("required_data", []), "notice": reason,
        }

    @staticmethod
    def _empty_result(notice: str, market_state: str) -> dict[str, Any]:
        return {
            "market_state": market_state, "provider": settings.effective_market_data_provider,
            "screener_run_id": None, "candidate_count": 0, "profiles": [],
            "notice": notice,
        }
