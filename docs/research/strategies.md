# 策略引擎与战法目录

## 1. 模块构成

源码：
- services/strategy-engine/strategy_core/strategy_engine.py：统一特征、打分函数、StrategyRegistry；
- services/strategy-engine/strategy_core/strategy_service.py：定义初始化、启停、参数版本和信号持久化；
- apps/api/app/api/routes/strategy.py：HTTP 接口。

策略不直接连接数据库，也不持有券商对象。输入为 symbol + context，输出统一 StrategySignalResult。

## 2. 统一信号结构

StrategySignalResult 包含 symbol、strategy_key、hit、score、confidence、reasons、risk_tags、feature_snapshot、market_fit_score 和 conflict_tags。

hit 与 score 是不同概念：分数可以有高低，但只有达到 hit_threshold 才算命中。Profile 推荐准入和综合推荐使用 hit 状态筛选，而不是只看 score 高低。

## 3. 共享特征构建

_build_features(context) 整理：
- 最新价格、开高低、涨跌幅、昨收；
- MA5、MA10、MA20、MA60；
- 量比、成交额比；
- 趋势强度、前 20 日收盘压力位突破幅度；
- 5 日动量、近 10 日区间；
- 上下影线、实体和回撤比例；
- MACD 柱及前一根柱；
- VWAP 偏离；
- 换手、主力净流入、大单净流入；
- 事件、龙虎榜、回购和业绩增速输入。

调用方只提供 context 中真实可得字段。未提供的资金、事件和换手字段会使用默认值，不代表这些事件不存在。推荐方案当前不会凭空生成事件或资金流证据。

## 4. 当前 20 个内置战法

| key | 名称 | 分类 | 风险级别 |
|---|---|---|---|
| first_board_breakout | 首板打板 | emotion | high |
| second_board_follow | 二板接力 | emotion | high |
| broken_board_recover | 炸板回封 | emotion | high |
| platform_breakout | 平台突破 | trend | medium |
| volume_breakout | 放量突破 | trend | medium |
| n_shape_breakout | N 字突破 | trend | medium |
| macd_second_cross | MACD 二次金叉 | volume_price | medium |
| vwap_reversion | VWAP 回归 | volume_price | medium |
| main_fund_inflow | 主力净流入增强 | fund | high |
| event_catalyst | 公告催化 | event | medium |
| reverse_wrap_board | 反包板 | emotion | high |
| dragon_return | 龙回头 | emotion | high |
| golden_phoenix_limitup | 金凤凰涨停 | emotion | high |
| low_volume_pullback | 缩量回踩 | trend | medium |
| ma_bullish_align | 均线多头排列 | trend | medium |
| ma_expand | 均线粘合发散 | trend | medium |
| amount_expand | 成交额放大 | volume_price | medium |
| lhb_resonance | 龙虎榜游资共振 | fund | high |
| large_order_netbuy | 大单净买入 | fund | medium |
| buyback_support | 回购增持 | event | low |

规则实现分别是 _score_xxx() 函数，STRATEGY_SPECS 将 key、名称、分类、风险级别和 evaluator 绑定。新增规则时应同步更新测试和本表。

## 5. 市场状态适配

HeuristicStrategy._market_fit_factor() 按 category 和 market_state 乘以适配因子。emotion、trend 在弱势或恐慌市场中折扣更明显；fund、event 等类别有各自矩阵。

当前 hit_threshold 默认 60；panic 状态下 emotion/trend 使用特殊阈值 64。市场状态来自调用方，不是行情系统自动推导出的指数状态。使用不准确的 market_state 会改变策略排序。

## 6. 策略生命周期

StrategyService.ensure_definitions() 首次使用时将内置 STRATEGY_SPECS 实例化到 strategy_definitions，默认 enabled=True、validation_status=disabled、version=1.0.0。`enabled` 只是人工开关，不代表策略已经通过验证。

支持 list_definitions、get_definition、toggle、set_validation_status、update_params、param_history、evaluate 和 evaluate_batch。`set_validation_status(..., status="passed", report=...)` 仅接受至少3折、每折训练样本≥252根/测试样本≥63根、最终 holdout≥126根；训练/测试窗口按 expanding-window 顺序扩展且互不重叠，最终 holdout 位于全部样本外测试窗口之后并未参与调参；每折/最终参数搜索次数之和与总次数一致；每折与 holdout 指标及成本假设齐全且数值有效（胜率0–1、换手/盈亏比/成本非负），每个样本外评估必须 `execution_constraints_verified=true`，报告必须绑定源快照 SHA-256、代码提交 SHA、策略版本和成本模型版本，并且 `promotion_eligible=true`。

**重要实现边界：当前 update_params() 会保存 default_params、version 和 StrategyParamVersion 历史，但 StrategyRegistry.evaluate() 的启发式公式并未读取这些 params_json。** 因此“参数版本可保存”不等于“参数已经动态控制打分”。不要承诺任意参数调整都实时改变策略行为；真正接入参数驱动前，需给 StrategyBase/evaluator 定义明确参数协议并增加端到端测试。

策略晋级门禁：`StrategyDefinition.validation_status` 取 `disabled / pending / passed / failed`，并持久化 `validation_report_json`。数据库迁移 13 为历史策略统一填充 `disabled`；新建策略同样默认 `disabled`。只有 `enabled=true AND validation_status=passed` 的策略会由 `StrategyDefinitionRepository.enabled_keys()` 返回，综合推荐和多方案推荐均不再回退到内置战法。综合推荐还要求候选至少命中一项已晋级战法，否则不分配推荐分数、不进入榜单。手动策略评估接口仍可用于诊断，但诊断命中不代表推荐准入。

## 7. API

- GET /api/strategy/list
- GET /api/strategy/{strategy_key}
- POST /api/strategy/evaluate
- POST /api/strategy/toggle
- POST /api/strategy/params/update

`/list` 返回 `validation_status`，详情接口返回 `validation_report`。当前没有面向客户端的晋级写接口；`set_validation_status` 是内部服务能力，必须由可信的 Walk-forward 验证流水线调用。

/evaluate 接收 StrategyEvaluateRequest，其中 context 由调用方提供。批量评估应复用同一上下文口径。

## 8. 晋级门禁与当前限制

- Walk-forward 验证报告必须使用 expanding-window + sealed final holdout，至少 3 折；holdout 不得参与参数选择。
- 样本外折和最终 holdout 均需提供年化、夏普、最大回撤、Calmar、换手、胜率、盈亏比、基准收益和完整成本假设；还要校验训练/测试日期窗口、最小样本量、holdout 时间隔离和参数试验次数可追溯。
- 参数搜索试验次数必须记录且各折/最终参数选择次数之和必须等于总次数；缺失字段、时间窗口重叠、holdout 泄漏、负成本、执行限制未核验、来源版本缺失或 `promotion_eligible` 不为 true 时，策略不能设为 passed。
- 当前已完成报告结构校验、状态持久化和推荐准入过滤；技术指标类策略已能通过 StrategyBacktestEvaluator 接入单次日线回测，Walk-forward 执行结果自动写入策略注册表的端到端编排尚未接通。报告结构校验不等于证明指标真实性；在可信验证流水线接通前，不应调用内部状态更新方法晋级策略，默认策略全部保持 disabled。

## 9. 新增策略检查清单

- 使用共享特征，不在策略里重复实现不同口径的 MA/量比；
- 规定缺失数据行为，不用未经核验的 0 伪装成真实数据；
- evaluator 说明命中理由和风险标签；
- hit_threshold 与市场状态关系经过测试；
- feature_snapshot 包含复核该信号所需的关键输入；
- 加策略注册表测试、边界值测试；
- 在 strategy_service 和 API 层验证持久化行为；
- 若参数可调，测试证明参数确实进入 evaluator，而不只是保存入库。\n\n## 10. 策略回测适配边界\n\n- Backtest API 的 `strategy_key` 显式选择注册表战法；未指定时保留旧 MA5/MA20 兼容策略。\n- 策略 evaluator 每次只看到截至当前收盘的历史 bars 前缀；未来 bars 不参与当前信号。\n- 现有 T+1 开盘撮合、停牌/涨跌停阻断、成本模型和风控退出不由策略 evaluator 改写。\n- VWAP、主力资金、公告事件、龙虎榜、大单资金、回购/业绩类战法目前缺少可用的 PIT 外部证据，回测适配器会 fail closed。不能用当前快照或默认 0 伪造历史输入。\n- market_state 暂为整次请求的静态输入，默认 neutral；尚未具备逐日 PIT 市场状态序列。\n

## 11. 参数化信号与 Walk-forward 晋级

- 注册表 evaluator 目前支持 `strategy_params.hit_threshold`（40–90），默认值保持原有策略阈值；Walk-forward 仅搜索 50、55、60、65、70 五个候选阈值。
- 训练参数选择、每折 OOS、最终 holdout 均由真实 BacktestService 执行并持久化；最终 holdout 不参与参数选择。
- 当前不是每个战法都有独立参数空间。没有实现并测试的策略特有参数不得放入搜索空间，也不能声称已优化。
- 只有所有 OOS 折及 holdout 均满足回测文档所列绩效阈值和执行证据要求，才允许 validation_status 变为 passed。
