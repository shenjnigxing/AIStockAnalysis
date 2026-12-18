"""Walk-forward validation with a sealed final holdout.

This module is deliberately independent from the execution backtester. Callers
must pass bars from an already verified immutable snapshot and an evaluator
that preserves the project's T-close / T+1-open execution semantics.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Callable, Mapping, Sequence


REQUIRED_METRICS = (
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


class WalkForwardValidationError(ValueError):
    """Raised when validation inputs cannot support an auditable split."""


@dataclass(frozen=True)
class WalkForwardConfig:
    folds: int = 3
    test_bars: int = 63
    holdout_bars: int = 126
    min_train_bars: int = 252
    max_parameter_trials: int = 100

    def __post_init__(self) -> None:
        if self.folds < 3:
            raise WalkForwardValidationError("walk-forward 至少需要 3 折。")
        if min(self.test_bars, self.holdout_bars, self.min_train_bars) <= 0:
            raise WalkForwardValidationError("训练、测试和 holdout 区间长度必须为正数。")
        if self.max_parameter_trials <= 0:
            raise WalkForwardValidationError("参数搜索试验次数必须为正数。")


@dataclass(frozen=True)
class ValidationWindow:
    fold: int
    train_start: int
    train_end: int
    test_start: int
    test_end: int


def _trade_date(bar: Any) -> Any:
    if isinstance(bar, Mapping):
        return bar.get("trade_date")
    return getattr(bar, "trade_date", None)


def build_validation_windows(
    bars: Sequence[Any], config: WalkForwardConfig
) -> tuple[tuple[ValidationWindow, ...], tuple[Any, ...], tuple[Any, ...]]:
    """Return expanding-window folds, development bars, and sealed holdout bars."""
    if not bars:
        raise WalkForwardValidationError("缺少回测样本。")
    dates = [_trade_date(bar) for bar in bars]
    if any(value is None for value in dates):
        raise WalkForwardValidationError("存在缺失交易日期，不能构造时间切分。")
    if any(left >= right for left, right in zip(dates, dates[1:])):
        raise WalkForwardValidationError("交易日期必须严格递增且不能重复。")

    development_end = len(bars) - config.holdout_bars
    required_development = config.min_train_bars + config.folds * config.test_bars
    if development_end < required_development:
        raise WalkForwardValidationError(
            f"样本不足：开发区至少需要 {required_development} 根，"
            f"另需最终 holdout {config.holdout_bars} 根。"
        )

    first_test_start = development_end - config.folds * config.test_bars
    windows = []
    for fold_index in range(config.folds):
        test_start = first_test_start + fold_index * config.test_bars
        test_end = test_start + config.test_bars
        if test_start < config.min_train_bars:
            raise WalkForwardValidationError("训练样本不足，拒绝生成验证折。")
        windows.append(
            ValidationWindow(
                fold=fold_index + 1,
                train_start=0,
                train_end=test_start,
                test_start=test_start,
                test_end=test_end,
            )
        )
    return (
        tuple(windows),
        tuple(bars[:development_end]),
        tuple(bars[development_end:]),
    )


def _validate_metrics(metrics: Mapping[str, Any], label: str) -> dict[str, Any]:
    missing = [key for key in REQUIRED_METRICS if key not in metrics or metrics[key] is None]
    costs = metrics.get("cost_assumptions")
    if not isinstance(costs, Mapping):
        missing.append("cost_assumptions")
    else:
        missing.extend(
            f"cost_assumptions.{key}"
            for key in REQUIRED_COST_FIELDS
            if key not in costs or costs[key] is None
        )
    if missing:
        raise WalkForwardValidationError(f"{label} 缺少必需指标/成本假设：{', '.join(missing)}")
    for key in REQUIRED_METRICS:
        value = metrics[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            raise WalkForwardValidationError(f"{label} 指标 {key} 不是有限数值。")
    return dict(metrics)


def run_walk_forward_validation(
    bars: Sequence[Any],
    *,
    config: WalkForwardConfig,
    select_parameters: Callable[[Sequence[Any], int], tuple[Mapping[str, Any], int]],
    evaluate: Callable[[Mapping[str, Any], Sequence[Any]], Mapping[str, Any]],
    promotion_check: Callable[[Sequence[Mapping[str, Any]], Mapping[str, Any]], bool],
) -> dict[str, Any]:
    """Run rolling OOS folds and one final holdout without exposing holdout to tuning.

    select_parameters receives only the current training slice (or the complete
    development slice for final holdout parameters). The holdout is passed only
    to evaluate(), after parameter selection has completed.
    """
    windows, development_bars, holdout_bars = build_validation_windows(bars, config)
    fold_reports: list[dict[str, Any]] = []
    total_trials = 0

    for window in windows:
        train = bars[window.train_start:window.train_end]
        test = bars[window.test_start:window.test_end]
        params, trials = select_parameters(train, config.max_parameter_trials)
        if not isinstance(params, Mapping):
            raise WalkForwardValidationError("参数搜索必须返回参数映射。")
        if not isinstance(trials, int) or trials <= 0 or trials > config.max_parameter_trials:
            raise WalkForwardValidationError("参数搜索试验次数无效或超过配置上限。")
        total_trials += trials
        metrics = _validate_metrics(evaluate(params, test), f"第 {window.fold} 折样本外")
        fold_reports.append({
            "fold": window.fold,
            "train_start": _trade_date(train[0]).isoformat(),
            "train_end": _trade_date(train[-1]).isoformat(),
            "test_start": _trade_date(test[0]).isoformat(),
            "test_end": _trade_date(test[-1]).isoformat(),
            "train_bars": len(train),
            "test_bars": len(test),
            "parameter_trials": trials,
            "metrics": metrics,
        })

    # Final parameter selection is confined to development data. The sealed
    # holdout is not supplied to the selector, nor used to revise parameters.
    final_params, final_trials = select_parameters(
        development_bars, config.max_parameter_trials
    )
    if not isinstance(final_params, Mapping):
        raise WalkForwardValidationError("最终参数搜索必须返回参数映射。")
    if not isinstance(final_trials, int) or final_trials <= 0 or final_trials > config.max_parameter_trials:
        raise WalkForwardValidationError("最终参数搜索试验次数无效或超过配置上限。")
    total_trials += final_trials
    holdout_metrics = _validate_metrics(
        evaluate(final_params, holdout_bars), "最终 holdout 样本外"
    )

    report = {
        "validation_method": "expanding_window_walk_forward_with_sealed_holdout",
        "fold_count": len(fold_reports),
        "folds": fold_reports,
        "final_holdout": {
            "start": _trade_date(holdout_bars[0]).isoformat(),
            "end": _trade_date(holdout_bars[-1]).isoformat(),
            "bars": len(holdout_bars),
            "parameter_trials_before_holdout": final_trials,
            "metrics": holdout_metrics,
        },
        "parameter_search_trials": total_trials,
        "multiple_testing_warning": (
            "参数搜索存在多重检验和过拟合风险；试验次数已记录，"
            "不能仅凭单次最优结果认定策略有效。"
        ),
        "holdout_used_for_parameter_selection": False,
        "promotion_eligible": False,
    }
    report["promotion_eligible"] = bool(
        promotion_check([item["metrics"] for item in fold_reports], holdout_metrics)
    )
    return report
