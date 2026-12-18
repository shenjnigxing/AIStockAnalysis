# 推荐引擎与多方案榜单

## 1. 模块职责

源码：
- recommendation.py：综合推荐融合；
- profiles.py：多偏好方案排名；
- data_quality.py：实时行情、历史日线和日振幅质量；
- llm_explainer.py：文本解释和反向论据；
- replay_link.py：推荐与复盘数据的连接；
- API：apps/api/app/api/routes/recommendation.py。

推荐服务不是扫描器。它读取已持久化候选池、实时行情和日线，再对候选做质量门槛和策略融合。

## 2. 输入数据与硬过滤

综合推荐：
- 从 active provider 获取最新 ScreenerRun；
- 读取其候选，按 symbol 去重，保留更高 base_score 并合并风险提示；
- 获取同 provider 的最新实时行情；
- quote_quality_issue 拒绝无效、无时间戳或过期 quote；
- 最近 60 根日线中至少有 20 根通过 daily_history_quality_issue；
- 只读取 `enabled=true AND validation_status=passed` 的策略执行 StrategyRegistry；无已晋级策略命中时不计算推荐分数、不生成榜单项。

多方案推荐：
- 读取最新候选 run、quote、StockMaster 名称；
- 当前显式排除名称以 ST / *ST 开头的证券；
- 对每个标的读取最多 60 根日线，并通过日线质量检查；
- 同样执行策略注册表，再进行方案级核心战法准入。

## 3. 综合推荐打分

RecommendationService 当前分层：
- strategy_strength：命中策略分数的均值；没有命中时为 0；
- resonance_score：命中数量、策略强度、市场适配度组合并裁剪到 0–100；
- quant_score：candidate.base_score × 45% + strategy_strength × 35% + resonance_score × 20%；
- risk_score：由 risk_tags 和 market_state 计算，最高封顶 60；
- llm_score_adjustment：可选解释模型返回的建议调整值，仅保留用于审计观察，不参与排序；
- total_score：clip(quant_score - risk_score, 0, 100)。

等级：A ≥78；B ≥63；C ≥48；低于 48 为 D。

_action_suggestion() 会根据 level、market_state 和 risk_score 映射到执行前复核、谨慎观察、观察突破、持续观察、进一步研究或暂不考虑。它不是自动委托指令。

## 4. 风险扣分

主要 tag：
- high_volatility；
- low_liquidity；
- weak_volume；
- market_state_conflict；
- missing_daily_history；
- liquidity_conflict。

风险描述由 risk_notes 输出。market_state=weak、panic、neutral 另有额外扣分。不要只看总分；必须同时检查风险标签、反向论据和数据质量。

## 5. LLM 解释边界

MockLLMExplainer 永远 adjustment=0，并标记说明为 MOCK。OpenAICompatExplainer 通过 /chat/completions 调用 OpenAI-compatible endpoint：
- 只请求 JSON：adjustment、explanation、counter_arguments；
- adjustment 夹在 -4 到 +4；
- explanation 最长 600 字符；
- counter_arguments 最多 4 条；
- 超时、网络失败、缺 key、模型返回无效 JSON 时退化为 Mock 文本，并标记 degraded。

当前采用方案 B：LLM 只负责解释与反向论据，不参与 total_score、等级或排序。模型返回的 adjustment 仍写入 llm_score_adjustment 作为诊断字段，但仅供审计，不得在 API/UI 中描述为已应用的分数修正。模型超时、网络失败、缺 key 或无效 JSON 时退化为 Mock 文本并标记 degraded；量化排序保持不变。

## 6. 多方案评分与门槛

RecommendationProfileService 提供独立方案卡片，策略权重各不相同。只有 `enabled=true AND validation_status=passed` 的战法会参与计算；信号再按各自 PROFILE_CORE_HITS 和 _profile_gate_issue 判断准入。只有 hit=True 的策略才进入方案策略分加权平均；未命中战法不能通过非命中分数抬高排名。

| key | 名称 | 核心规则 |
|---|---|---|
| tech_growth_trend | 科技趋势成长 | 暂不可用；缺少带历史时点的行业分类和总/流通市值，不能证明科技行业及 30–300 亿元范围 |
| trend_pullback | 趋势回踩低吸 | 命中回踩/修复战法；现价不低于 MA20；近5日确有回撤；量比 ≤1.0；价格距 MA10 ≤3%；放量下跌（单日跌幅≤-3%且量比≥1.2）直接排除 |
| volume_breakout | 放量突破进攻 | 命中突破战法；突破近 20 日压力位；量比或成交额比至少 1.2 |
| low_vol_defensive | 低波动稳健观察 | 命中趋势战法；近 10 日平均日振幅 ≤3%；近 20 日平均成交额 ≥2000 万元 |
| selective_swing | 精选波段机会 | 命中至少一项指定波段核心战法 |
| sector_rotation | 行业轮动与资金流向 | 不生成；缺少行业指数、成分映射、行业相对强度与连续资金流 |
| event_driven | 事件驱动与基本面改善 | 不生成；缺少可追溯公告、业绩、订单和回购证据 |

方案榜单另有统一最低门槛：综合评分必须 ≥60 分，且至少有 2 只合格标的；任一条件不满足时该方案返回 empty、items=[]，不会用低分标的凑榜，并返回合格数量和门槛说明。阈值可由单个方案 spec 覆盖。短期过热另有排除规则：近 5 日涨幅 >20%、近 20 日涨幅 >45% 或价格偏离 MA20 >20% 时不进入方案榜。其他股票按过热扣分、日振幅和市场状态扣分排序。

低波动门槛的 3% 和 2000 万元是当前业务阈值，尚不能当作经过历史收益优化后的最优参数。

## 7. 风险指标的统一口径

average_daily_range_pct(bars, period=10) 是最近 10 根有效日线平均 (high-low)/close ×100，返回 None 表示历史不足或数据不可用。它不是年化波动率，也不是收盘收益率标准差。

候选筛选器可能存有旧的 volatility_X 标签。多方案榜单重算近 10 根平均日振幅，并剔除旧 volatility_X 后再写入当前值；综合推荐也在同一 ordered daily-bar snapshot 上重算。页面展示振幅数值时使用“近10日平均日振幅”，不要简写成“波动率”而不解释。

## 8. 数据和代码缺口

- 证券主数据 StockMaster 当前没有行业分类和市值时点字段，科技成长保持 unavailable。
- profiles 的当前 context 只组装行情与日线，未从事件、龙虎榜、回购或财务数据源注入证据；即使通用策略目录有 event/fund 战法，也不能把它们解释成真实事件证据。
- 证券名称以 ST 开头的过滤不是完整的历史 ST 状态，也不能代替按交易日保存的证券状态。
- Profile 分数是启发式排序分，不等于胜率、收益概率或实盘回报。

## 9. API

- POST /api/recommendation/run
- GET /api/recommendation/latest
- GET /api/recommendation/top?limit=N
- GET /api/recommendation/history/list
- GET /api/recommendation/history
- GET /api/recommendation/profiles
- GET /api/recommendation/{symbol}

调整推荐算法时必须为公式、风险扣分、边界、数据缺失和 LLM 降级编写单测。