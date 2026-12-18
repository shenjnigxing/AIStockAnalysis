# 回测引擎与研究审计

## 1. 模块定位

核心文件：services/backtest-engine/backtest_core/backtest.py  
API：apps/api/app/api/routes/backtest.py  
Schema：apps/api/app/schemas/backtest.py  
持久化：BacktestJob、ResearchDataSnapshot、BacktestReport、BacktestTrade、BacktestEquityCurve、BacktestCompareRecord。

当前引擎为单标的、只做多的确定性日线回测。默认仍使用兼容的 MA5/MA20 动量信号；请求显式传入 `strategy_key` 时，使用策略注册表适配器逐日生成入场信号。它不是组合回测或自动参数寻优框架。

## 2. 默认历史门槛

MIN_BARS=756，约三年 A 股交易日数量。Service 默认拒绝不足 756 根日线。构造器允许单元测试注入较小 min_bars，但不能通过 API 请求缩短生产门槛。

策略预热至少 21 根日线；756 是正式历史样本质量门槛。README 和旧运行手册中仍出现的 21 根回测最低门槛已过期，以代码 MIN_BARS=756 为准。

## 3. 价格口径

仅接受所有 bar 的 adjustment_basis 都明确等于 raw：
- raw：未复权原始行情，执行回放接受；
- qfq / hfq：拒绝；
- unknown：拒绝。

原因：复权价序列不是历史真实成交价格，不能用于模拟开盘成交。同步常规日线使用 adjust="" 并标记 raw；若上游口径发生变化，必须同步修改归一化和测试。

## 4. 不可变研究数据快照

每次回测先从 active provider 查询区间日线：
1. 标准化为 canonical row，包括 OHLCV、amount、provider、调整口径、入库时间、停牌和涨跌停字段；
2. 校验价格、成交量和成交额为有限值；
3. 序列化 JSON，sort_keys、固定分隔符、allow_nan=False；
4. 对完整 JSON 计算 SHA-256；
5. 使用内容哈希查重并写入 ResearchDataSnapshot；
6. 再通过 _bars_from_snapshot() 校验哈希并重建 bar 对象；
7. 后续回测只读快照，不再读取可变 daily_bars。

BacktestJob 记录 snapshot_id、snapshot_sha256、code_commit_sha、strategy_version、cost_model_version。若 SHA-256 不一致，拒绝执行。

历史 bar 缺失 ingested_at 会计入 missing_ingestion_timestamp_count；这不影响读取，但会使 ingestion_provenance_complete / provenance_complete 为 false。快照不可变并不意味着其所有外部来源证据都完整，因此必须同时看 provenance metrics。

## 5. 信号与成交时点

当前策略：
- MA5 > MA20；
- 收盘价 > MA5；
- 5 日动量 > 1%；
- 空仓时产生买入信号；
- 持仓后触发止损、止盈或收盘跌破 MA20 时产生卖出信号。

信号使用 t 日收盘可得信息。订单先放入 pending_order，只能在下一根交易日 bar 的 open 成交。

执行模型标记为 signal_after_close_fill_next_session_open。成交明细同时保存 signal_date / signal_price 和 trade_time / price，便于复盘信号与实际执行价格差异。

最后一根 bar 的信号没有下一根开盘价，因此保持 pending，不成交。回测结束时持仓按最后收盘价估值，不使用同日收盘价强制平仓。

## 6. A 股执行限制

_execution_block_reason() 在开盘执行前检查：
- is_suspended 必须明确；unknown 阻断；
- 停牌日阻断；
- 涨停价、跌停价、规则来源和规则版本必须完整；
- 买入 open >= limit_up_price 阻断；
- 卖出 open <= limit_down_price 阻断；
- 卖出 trade_date 必须晚于 entry_date，遵守 T+1。

买入数量按 100 股整数倍向下取整。未知执行规则的 bars 不可用于成交，回测会统计 execution_restriction_counts、unknown_suspension_bars、unknown_price_limit_bars。

如果历史期间任一日停牌或涨跌停元数据未知，execution_constraints_verified 为 false，任务状态为 degraded，performance_status=degraded_execution_constraints_unknown。此时指标不能作为已验证的可成交收益。

## 7. 成交成本和容量限制

默认参数：
- initial_cash：1,000,000；
- commission：0.03%，最低 5 元；
- stamp_tax：2023-08-28 起默认 0.05%，卖出侧；
- slippage：0.08%；
- market_impact_bps：5 bps；
- max_participation_rate：10%；
- position_limit：30%；
- stop_loss：6%；
- take_profit：14%。

若回测起始日期早于 2023-08-28，必须由调用方显式给 stamp_tax，避免套用当前税率到历史区间。override 是本次运行统一费率，不是分时段历史费率表。

市场冲击使用前 20 个交易日平均成交额：
- 前 20 日缺失或任何一日成交额无效：liquidity_history_unknown；
- 单笔名义金额超过历史平均成交额 × max_participation_rate：participation_limit_exceeded；
- 冲击率 = impact_bps / 10000 × sqrt(order_notional / trailing_average_turnover)。

每次成交在开盘价基础上叠加滑点和冲击。该模型是简化估计，不是盘口回放或实证校准。费用模型未覆盖所有券商、交易所和特殊品种收费细节；报告必须展示成本模型版本和参数。

## 8. 指标口径

报告当前提供：total_return、annual_return、benchmark_return、excess_return、max_drawdown、volatility、downside_volatility、sharpe、sortino、calmar、win_rate、pnl_ratio、turnover、avg_holding_days、total_trades、ending_cash、ending_market_value、ending_equity、pending_orders_at_end、unfilled_order_count、execution_restriction_counts、execution_constraints_verified、market_impact_cost、slippage_cost、cost_impact、capacity_hint、research_provenance。

年化按 252 个交易日计算。Sharpe/Sortino/Calmar 当前为简化比率公式，需谨慎解释无交易样本、极低波动和小样本情形。benchmark_return 当前用所选单标的首尾收盘价计算，不应称为宽基指数基准。

## 9. API 请求参数

POST /api/backtest/run 请求字段：
- name、type、symbol、start_date、end_date；
- initial_cash；
- position_limit；
- commission、stamp_tax；
- slippage；
- market_impact_bps；
- max_participation_rate；
- stop_loss、take_profit。

主要查询：GET /api/backtest/jobs、GET /api/backtest/report/{job_id}、GET /api/backtest/report/{job_id}/detail、GET /api/backtest/trades/{job_id}、GET /api/backtest/equity/{job_id}、POST /api/backtest/compare。

## 10. 版本与重构要求

改变特征、策略、标准化或成本公式时必须更新 NORMALIZATION_VERSION、STRATEGY_VERSION、COST_MODEL_VERSION、参数快照、回测报告中的 provenance、对应的回归测试和文档。

不允许对旧任务静默套用新公式。需要比较不同算法时创建不同任务并明确版本。

## 11. Walk-forward 与最终 Holdout（新增验证内核）

实现入口：`services/backtest-engine/backtest_core/walk_forward.py`。

当前提供独立的验证切分与评估编排能力：
- expanding-window 至少 3 折；每折训练区间严格早于测试区间，折间测试区间连续且不重叠；
- 最终 holdout 从开发样本尾部独立切出；参数选择器只接收训练/开发区间，holdout 只传给最终评估器；
- 每折及最终 holdout 强制要求年化收益、夏普、最大回撤、Calmar、换手、胜率、盈亏比、基准收益、完整成本假设和 `execution_constraints_verified=true`；成本必须是有限非负数，胜率在 0–1 范围内；
- 验证报告必须绑定 64 位源行情快照 SHA-256、40 位代码提交 SHA、策略版本和成本模型版本；
- 记录参数搜索试验次数，并输出多重检验风险提示；
- 日期缺失、重复/乱序、样本不足、指标缺失、成本假设缺失/负数、执行限制证据不完整、来源版本缺失或试验次数越界均 fail closed。

调用方必须传入来自已验证不可变快照的 bars，以及保持 T 日收盘产生信号、T+1 日开盘成交语义的评估器。该模块不自行读取行情、不生成行情、不修改既有快照，也不改变执行器的 756 根正式历史门槛。

**集成状态：策略注册表的技术指标战法已可通过 `strategy_key` 接入单次回测；Walk-forward 尚未接入真实参数搜索、逐折回测编排、验证报告持久化和自动策略晋级。** 在这些接线和端到端测试完成前，不得将任何策略标记为已通过样本外验证。

## 12. 明确未实现

当前仍没有 BacktestService/API 持久化报告与真实参数搜索器的集成、策略注册表晋级门禁、多股票组合资金分配和组合级滑点、point-in-time 股票池/行业/市值/财务快照、完整历史停牌与涨跌停数据、盘口级执行仿真、排队和部分成交。验证内核尚未接入业务闭环，不能用“新增模块”声称策略已经完成样本外验证。\n\n## 13. 策略注册表回测适配器（增量）\n\n- API 请求可指定 `strategy_key`；省略时继续使用原 MA5/MA20 兼容策略，不改变既有任务行为。\n- `StrategyBacktestEvaluator` 每个交易日只接收截至当日收盘的 bars 前缀，返回该策略的 `hit`；成交仍由既有 T+1 开盘撮合器执行，止损/止盈/MA20 趋势退出规则不变。\n- Job 参数和 provenance 记录策略 key 与 evaluator 版本，避免不同战法共用一个模糊版本号。\n- `vwap_reversion`、资金流、事件、龙虎榜、回购等依赖外部证据的战法，在相应 PIT 日快照接入前明确拒绝回测，不把缺失字段当作 0。\n- 当前 `market_state` 是请求级静态输入，默认 neutral；不能将其误认为逐日历史市场状态。Walk-forward 集成时必须换成每个决策日的 PIT 市场状态序列，或固定 neutral 做独立实验。\n

## 14. 真实 Walk-forward 回测编排

- API：`POST /api/backtest/walk-forward/run`，必须指定已注册且支持 PIT 日线输入的 `strategy_key`。
- 固定使用至少 3 折 expanding-window；训练窗、每折样本外窗、最终 holdout 均不少于 756 根日线，因此三折配置至少需要 3780 根真实日线。不得为 Walk-forward 降低单次回测的 756 根门槛。
- 完整行情区间先生成并校验不可变快照；各训练/测试/holdout 切片从已校验快照解码。每一次候选参数训练、样本外折和 holdout 都调用真实 BacktestService，生成独立持久化 BacktestJob/Report/Trades/EquityCurve。
- 当前真实参数搜索只支持注册表通用参数 `hit_threshold`，候选为 50/55/60/65/70，训练目标为 Sharpe 减最大回撤；每折独立选择，最终 holdout 参数只用完整 development 区间选择。尚不能宣称其他策略特有参数已纳入搜索。
- 自动晋级要求每折及最终 holdout 同时满足：年化收益高于基准、Sharpe≥1.0、最大回撤≤25%、Calmar≥0.8、盈亏比≥1.0，且执行限制证据完整。任一折不满足即不晋级。
- 验证报告写入策略定义的 `validation_report_json`，并列出训练与样本外 BacktestJob ID；只有通过完整报告门禁的策略状态才会写为 passed。
- `market_state` 当前仍是整次请求的静态输入，默认 neutral；本接口没有把它伪装成逐日历史市场状态。
