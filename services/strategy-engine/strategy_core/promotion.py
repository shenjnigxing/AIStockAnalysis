"""Auditable strategy-promotion rules shared by lifecycle services and tests."""

from __future__ import annotations

from math import isfinite
from typing import Any, Mapping

REQUIRED_VALIDATION_METRICS = (
    "annual_return",
    "sharpe",
    "max_drawdown",
    "calmar",
    "turnover",
    "win_rate",
    "pnl_ratio",
    "benchmark_return",
)
REQUIRED_COST_FIELDS = ("commission", "stamp_tax", "slippage", "market_impact_bps")


def _metrics_issue(metrics: Any, label: str) -> str | None:
    if not isinstance(metrics, Mapping):
        return f"{label}指标缺失"
    for key in REQUIRED_VALIDATION_METRICS:
        value = metrics.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            return f"{label}指标缺失或无效：{key}"
    costs = metrics.get("cost_assumptions")
    if not isinstance(costs, Mapping):
        return f"{label}成本假设缺失"
    for key in REQUIRED_COST_FIELDS:
        value = costs.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            return f"{label}成本假设缺失或无效：{key}"
    return None


def validation_report_issue(report: Mapping[str, Any]) -> str | None:
    """Return a fail-closed reason unless the report proves full validation."""
    if report.get("validation_method") != "expanding_window_walk_forward_with_sealed_holdout":
        return "验证方法不是受支持的 Walk-forward + sealed holdout"
    fold_count = report.get("fold_count")
    folds = report.get("folds")
    if isinstance(fold_count, bool) or not isinstance(fold_count, int) or fold_count < 3:
        return "Walk-forward 验证折数不足3折"
    if not isinstance(folds, list) or len(folds) != fold_count:
        return "Walk-forward 折报告不完整"
    if report.get("holdout_used_for_parameter_selection") is not False:
        return "最终 holdout 未被证明与参数选择隔离"
    trials = report.get("parameter_search_trials")
    if isinstance(trials, bool) or not isinstance(trials, int) or trials <= 0:
        return "参数搜索试验次数缺失或无效"
    if report.get("promotion_eligible") is not True:
        return "Walk-forward / holdout 未达到晋级条件"
    for index, fold in enumerate(folds, start=1):
        if not isinstance(fold, Mapping):
            return f"第{index}折报告无效"
        issue = _metrics_issue(fold.get("metrics"), f"第{index}折样本外")
        if issue:
            return issue
    holdout = report.get("final_holdout")
    if (
        not isinstance(holdout, Mapping)
        or isinstance(holdout.get("bars"), bool)
        or not isinstance(holdout.get("bars"), int)
        or holdout["bars"] <= 0
    ):
        return "最终 holdout 样本缺失"
    return _metrics_issue(holdout.get("metrics"), "最终 holdout 样本外")


def has_promoted_hit(hit_strategy_keys: set[str], promoted_strategy_keys: set[str]) -> bool:
    """A recommendation needs at least one hit from an explicitly promoted strategy."""
    return bool(hit_strategy_keys & promoted_strategy_keys)
