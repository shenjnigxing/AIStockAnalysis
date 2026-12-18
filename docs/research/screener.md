# 市场扫描器与候选池

## 1. 模块职责

源码：services/screener/screener_core/screener.py  
API：apps/api/app/api/routes/screener.py、candidates.py  
持久化模型：ScreenerRun、ScreenerCandidate、ScreenerPreset

扫描器读取 active provider 的实时行情快照，结合最近日线计算特征，执行用户过滤并对合格证券排序。它只负责建立候选池，不直接生成最终推荐，也不负责下单。

## 2. run() 输入

ScreenerService.run(filters, mode) 的常用过滤字段：
- min_change_pct / max_change_pct；
- min_price / max_price；
- min_amount；
- min_volume_ratio；
- max_volatility；
- include_symbols / exclude_symbols（服务中支持）；
- top_n（1–200）。

API Pydantic 模型 ScreenerFilters 对外定义主要字段；新增筛选条件时需同步 schema、service、页面表单和测试。

## 3. 特征计算

_calc_features() 基于最多 20 根最近日线：
- avg_daily_amount：最近 10 根日线平均成交额；
- avg_daily_volume：最近 10 根日线平均成交量；
- volatility：最近 10 根日线平均日振幅，(high-low)/close × 100；
- breakout：现价是否高于前一窗口的最高收盘价约 1%。

无日线时，代码保留 fallback 特征以完成扫描，但会打 history_unavailable / missing_daily_history 风险标签；推荐服务和多方案服务另有更严格的日线质量门槛。不要把扫描器有候选等同于可交易。

volume_ratio 和 amount_ratio 当前由 realtime quote 的成交量/成交额除以最近日线均值计算。实时快照值与完整交易日 bar 的口径可能存在时点差异，解释量比时应在前端标明数据时点，不能把它当作严格日终量比。

## 4. 候选基础分

_score_quote() 当前权重：
- 动量 momentum_score：34%；
- 流动性 liquidity_score：22%；
- 量比 volume_score：16%；
- 突破 breakout_score：18%；
- 稳定性 stability_score：10%。

分数是 0–100 的启发式排序分，不是收益概率，不是胜率，不应解释为预测涨幅。

## 5. 标签和风险提示

常用标签：history_unavailable、momentum、volume_expand、breakout、active_fund、low_volatility。

风险提示包括：missing_daily_history、high_volatility、low_liquidity、weak_volume_support、turnover_overheat、invalid_quote、volatility_X（以数字记录日振幅）。

标签只表达触发的规则，不代表独立事件证据。尤其资金流、行业、公告、龙虎榜等数据如果没有可靠输入，不得从价格走势推断出“主力流入”或“公告催化”。

## 6. 数据和去重

- 读取 latest_all(active_provider)。
- 同一股票仅处理一个最新 quote。
- 保存 ScreenerRun.filters_json 和 source_provider。
- 每个候选保存 symbol、base_score、rank_no、filter_snapshot、tags、risk_hints。
- recommendation 会再次按 symbol 去重，并重新校验实时价格和历史数据。

## 7. 接口

- POST /api/screener/run
- GET /api/screener/presets
- POST /api/screener/presets
- POST /api/screener/presets/{preset_id}/update
- GET /api/screener/candidates/latest
- GET /api/screener/candidates/top100
- GET /api/candidates/latest
- GET /api/candidates/top100

## 8. 扩展规则

新增特征或过滤项时：
1. 明确窗口长度和采样时点；
2. 统一缺失值语义，不能把缺失设成有利默认值；
3. 加对应纯函数/Service 测试；
4. 如新增输出字段，更新前端类型和 UI；
5. 保持 provider filter；
6. 对风险标签添加中文映射；
7. 同步文档中公式、窗口和口径。