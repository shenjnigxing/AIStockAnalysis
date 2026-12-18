# 一键研究流水线

## 1. 目标与源码

主要实现：services/research-pipeline/research_core/pipeline.py  
API：apps/api/app/api/routes/pipeline.py  
前端：apps/web/app/components/research-pipeline-panel.tsx  
持久化：ResearchPipelineRun（models.py / repositories/pipeline.py）

PipelineService 是编排器，不重新实现行情、筛选或策略算法。它通过 DataSyncService、ScreenerService、StrategyService 和 RecommendationService 串接已有领域能力。

## 2. 执行顺序

固定步骤在 STEP_ORDER 定义：

| 顺序 | step key | 业务目的 |
|---|---|---|
| 1 | master | 同步证券主数据 |
| 2 | calendar | 同步交易日历 |
| 3 | realtime | 获取当前行情快照 |
| 4 | universe | 确定本轮研究域 |
| 5 | daily | 为研究域同步历史日线 |
| 6 | screener | 在研究域内建立候选池 |
| 7 | strategies | 对研究域评估战法并汇总命中 |
| 8 | recommendation | 生成综合推荐结果 |

Universe 必须先于 daily 和 screener：只拉取本轮要研究的证券历史，筛选器不会把研究域外的证券放进候选池。

## 3. run() 输入

ResearchPipelineService.run() 接收：
- symbols：可选的明确证券列表；
- market_state：bullish / neutral / weak / panic；
- llm_enabled：是否启用推荐解释模型；
- top_n：候选上限，服务端限制在 1–200；
- lookback_days：日线回看天数，服务端至少 30。

空 symbols 时：
- 若配置了 MARKET_DATA_WATCHLIST，使用 watchlist；
- 否则从实时快照按成交活跃度选取研究域；
- 不使用虚构股票池。

前端面板当前将 llm_enabled 固定为 false。API 请求可以传入该值。

## 4. 每一步的状态和错误语义

StepResult 保存 step、label、status、duration_ms、detail、metrics。

一个 step 抛出异常时，pipeline 捕获异常并把该步骤标记 failed，不把错误替换成模拟行情。整体状态：
- master 失败：提前结束，status=failed；
- realtime 失败：提前结束，status=failed；
- screener 失败：结束并标 degraded；
- strategies 或 recommendation 失败：记录失败并允许最终 degraded；
- 全部关键环节完成：completed。

calendar、universe、daily、strategies 是按当前 run() 里的 step wrapper 记账；需查看每步 metrics 判断是否发生部分失败，不能仅凭总状态断言所有 symbol 都完整。

## 5. 数据一致性和隔离

- 本轮使用一个明确的 active market data provider。
- pipeline 不允许在真实数据源失败时改用 mock。
- screener 输入受到 universe 限制。
- recommendation 使用 active provider 的最新 screener run、对应 quotes 和 daily history。
- 每次运行写 ResearchPipelineRun，保存 provider、market_state、universe_json、steps_json、duration 和时间戳。
- Dashboard 和数据中心可以查询最后一次研究运行。

## 6. 运行方式

API：
- POST /api/pipeline/run
- GET /api/pipeline/latest

典型请求：
~~~json
{
  "market_state": "neutral",
  "llm_enabled": false,
  "top_n": 20,
  "lookback_days": 120
}
~~~

Web：首页或数据中心的“一键研究流水线”面板。可选择市场状态、可选输入证券列表和候选数量。前端显示每一步状态、耗时和明细。

## 7. 故障定位顺序

- master：检查 AkShare import、上游证券列表和 StockMaster。
- calendar：检查上游日期接口及交易日历数据覆盖。
- realtime：检查上游限流、quote_time 和实时快照数量。
- universe：检查 watchlist 或 realtime amount 排序。
- daily：检查历史窗口、限流、空响应、OHLC、交易日历缺口与 checkpoint。
- screener：检查 candidate filters 和 daily history。
- strategies：检查策略启用状态、可用日线和 StrategySignal 写入。
- recommendation：检查 screener run provider、realtime quote age、20 根有效日线、strategy enabled keys。

不要在上游失败时直接把 step 状态改成 completed。