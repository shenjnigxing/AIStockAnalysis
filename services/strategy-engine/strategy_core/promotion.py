"""Auditable strategy-promotion rules shared by lifecycle services and tests."""

from __future__ import annotations

from datetime import date
from math import isfinite
import re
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
MIN_PROMOTION_TRAIN_BARS = 252
MIN_PROMOTION_TEST_BARS = 63
MIN_PROMOTION_HOLDOUT_BARS = 126


def _metrics_issue(metrics: Any, label: str) -> str | None:
    if not isinstance(metrics, Mapping):
        return f"{label}指标缺失"
    for key in REQUIRED_VALIDATION_METRICS:
        value = metrics.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            return f"{label}指标缺失或无效：{key}"
    if float(metrics["turnover"]) < 0:
        return f"{label}换手率不能为负数"
    if not 0.0 <= float(metrics["win_rate"]) <= 1.0:
        return f"{label}胜率必须位于0到1之间"
    if metrics.get("execution_constraints_verified") is not True:
        return f"{label}执行限制证据不完整，不能用于策略晋级"
    if float(metrics["pnl_ratio"]) < 0:
        return f"{label}盈亏比不能为负数"
    costs = metrics.get("cost_assumptions")
    if not isinstance(costs, Mapping):
        return f"{label}成本假设缺失"
    for key in REQUIRED_COST_FIELDS:
        value = costs.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            return f"{label}成本假设缺失或无效：{key}"
        if float(value) < 0:
            return f"{label}成本假设不能为负数：{key}"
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
    provenance = report.get("provenance")
    if not isinstance(provenance, Mapping):
        return "验证报告来源证明缺失"
    snapshot_sha = provenance.get("source_snapshot_sha256")
    commit_sha = provenance.get("code_commit_sha")
    if not isinstance(snapshot_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", snapshot_sha):
        return "验证报告行情快照 SHA-256 缺失或无效"
    if not isinstance(commit_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
        return "验证报告代码提交 SHA 缺失或无效"
    if not isinstance(provenance.get("strategy_version"), str) or not provenance["strategy_version"].strip():
        return "验证报告策略版本缺失"
    if not isinstance(provenance.get("cost_model_version"), str) or not provenance["cost_model_version"].strip():
        return "验证报告成本模型版本缺失"
    trials = report.get("parameter_search_trials")
    if isinstance(trials, bool) or not isinstance(trials, int) or trials <= 0:
        return "参数搜索试验次数缺失或无效"
    if report.get("promotion_eligible") is not True:
        return "Walk-forward / holdout 未达到晋级条件"
    fold_trial_total = 0
    previous_test_end = None
    first_train_start = None
    for index, fold in enumerate(folds, start=1):
        if not isinstance(fold, Mapping):
            return f"第{index}折报告无效"
        try:
            train_start = date.fromisoformat(str(fold["train_start"]))
            train_end = date.fromisoformat(str(fold["train_end"]))
            test_start = date.fromisoformat(str(fold["test_start"]))
            test_end = date.fromisoformat(str(fold["test_end"]))
        except (KeyError, TypeError, ValueError):
            return f"第{index}折缺少有效训练/测试日期"
        if not train_start <= train_end < test_start <= test_end:
            return f"第{index}折训练区间与测试区间重叠或顺序错误"
        if first_train_start is None:
            first_train_start = train_start
        elif train_start != first_train_start:
            return "Walk-forward 训练窗口不是 expanding-window 结构"
        if previous_test_end is not None:
            if test_start <= previous_test_end:
                return "Walk-forward 样本外测试区间重叠"
            if train_end < previous_test_end:
                return "Walk-forward 后续训练窗口未包含此前测试区间"
        previous_test_end = test_end
        for field in ("train_bars", "test_bars", "parameter_trials"):
            value = fold.get(field)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                return f"第{index}折 {field} 缺失或无效"
        if fold["train_bars"] < MIN_PROMOTION_TRAIN_BARS:
            return f"第{index}折训练样本不足{MIN_PROMOTION_TRAIN_BARS}根"
        if fold["test_bars"] < MIN_PROMOTION_TEST_BARS:
            return f"第{index}折样本外测试不足{MIN_PROMOTION_TEST_BARS}根"
        fold_trial_total += fold["parameter_trials"]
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
    if holdout["bars"] < MIN_PROMOTION_HOLDOUT_BARS:
        return f"最终 holdout 样本不足{MIN_PROMOTION_HOLDOUT_BARS}根"
    try:
        holdout_start = date.fromisoformat(str(holdout["start"]))
        holdout_end = date.fromisoformat(str(holdout["end"]))
    except (KeyError, TypeError, ValueError):
        return "最终 holdout 缺少有效起止日期"
    if previous_test_end is None or holdout_start <= previous_test_end or holdout_end < holdout_start:
        return "最终 holdout 与 Walk-forward 测试区间重叠或顺序错误"
    final_trials = holdout.get("parameter_trials_before_holdout")
    if isinstance(final_trials, bool) or not isinstance(final_trials, int) or final_trials <= 0:
        return "最终 holdout 参数选择试验次数缺失或无效"
    if trials != fold_trial_total + final_trials:
        return "参数搜索试验总数与各折/最终参数搜索记录不一致"
    return _metrics_issue(holdout.get("metrics"), "最终 holdout 样本外")


def has_promoted_hit(hit_strategy_keys: set[str], promoted_strategy_keys: set[str]) -> bool:
    """A recommendation needs at least one hit from an explicitly promoted strategy."""
    return bool(hit_strategy_keys & promoted_strategy_keys)
