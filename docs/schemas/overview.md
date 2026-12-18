# 数据库 Schema 总览

## 1. 模型和迁移位置

- ORM：packages/db/stock_db/models.py
- Base：packages/db/stock_db/base.py
- Session / Engine：packages/db/stock_db/session.py
- Repository：packages/db/stock_db/repositories/
- Unit of Work：packages/db/stock_db/repositories/unit_of_work.py
- Migration：packages/db/stock_db/migrations.py

当前迁移版本：12。启动时 init_db() 先创建 metadata 中不存在的表，再按 MIGRATIONS 版本顺序执行未应用迁移并记录到 schema_migrations。

## 2. 表清单

| 分组 | 表 |
|---|---|
| 证券与日历 | stock_master、trading_calendar、event_feeds |
| 行情 | daily_bars、minute_bars、realtime_quotes |
| 同步与质量 | sync_jobs、sync_checkpoints、data_quality_issues |
| 筛选 | screener_presets、screener_runs、screener_candidates |
| 策略 | strategy_definitions、strategy_param_versions、strategy_runs、strategy_signals、strategy_live_whitelist |
| 推荐 | recommendation_runs、recommendations、recommendation_snapshots |
| 研究快照与回测 | research_data_snapshots、backtest_jobs、backtest_reports、backtest_trades、backtest_equity_curves、backtest_compare_records |
| 仿真 | paper_accounts、paper_orders、paper_trades、paper_positions、paper_assets |
| 实盘 | order_previews、live_orders、live_trades、live_positions、live_assets、broker_status_logs |
| 风控 | risk_configs、risk_events、kill_switch_status |
| 平台运维 | notifications、replay_records、replay_comments、system_configs、audit_logs、schema_migrations |
| 流水线 | research_pipeline_runs |

## 3. 关键唯一键和查询索引

- daily_bars：唯一键 (symbol, trade_date)，Repository upsert 使用。
- minute_bars：唯一键 (symbol, bar_time)。
- realtime_quotes：唯一键 (symbol, quote_time)。
- stock_master：symbol 唯一。
- event_feeds：组合唯一键 (symbol, event_date, event_type)。
- paper_positions：组合唯一键 (account_id, symbol)。
- live_positions：symbol 唯一。
- strategy_live_whitelist：strategy_key 唯一。
- system_configs：config_key 唯一。

其他索引主要围绕 symbol、trade_date、created_at 和 job_id 建立，具体声明以 models.py 为准。

## 4. 关键表用途

### 市场数据
- stock_master：证券代码、名称、市场和启用状态。
- trading_calendar：交易日历开市标志。
- daily_bars：日线 OHLC、成交量、成交额、来源、复权口径、入库时间和执行限制证据。
- minute_bars：分钟 OHLCV 及来源。
- realtime_quotes：实时快照与 quote_time。
- event_feeds：事件记录及其来源，当前并不等同于完整公告/基本面数据库。

### 研究
- screener_runs / screener_candidates：一轮筛选及其候选。
- strategy_definitions / strategy_param_versions：策略元数据、启停和参数版本。
- strategy_runs / strategy_signals：策略运行与每标的信号证据。
- recommendation_runs / recommendations：一轮推荐及结果。
- recommendation_snapshots：按证券、日期保存的推荐快照。
- research_pipeline_runs：完整流水线的步骤和摘要。
- research_data_snapshots：内容哈希寻址的不可变回测输入。

### 回测
- backtest_jobs：回测参数、输入快照 id/hash、代码提交 SHA、策略版本和成本模型版本。
- backtest_reports：指标 JSON。
- backtest_trades：成交价格、数量、信号日期、信号价格。
- backtest_equity_curves：按日权益。
- backtest_compare_records：两个 job 的比较结果 JSON。

### 交易和风控
- paper_accounts、paper_orders、paper_trades、paper_positions、paper_assets：仿真账本。
- order_previews、live_orders、live_trades、live_positions、live_assets：实盘委托、成交和资产状态。
- risk_configs：风控与灰度配置 JSON。
- risk_events：每次风控评估事件。
- kill_switch_status：熔断状态。
- strategy_live_whitelist：允许进入实盘链路的策略名单。

### 平台
- notifications：站内通知和去重键。
- replay_records：推荐、风控、模拟/实盘委托等可复盘事件。
- replay_comments：复盘备注。
- system_configs：用户可见设置。
- audit_logs：关键操作审计。
- schema_migrations：已应用迁移版本。

## 5. 来源与时间约定

- 数据库存储时间戳统一为 naive UTC；由 stock_common.clock.utcnow() 创建。
- 业务交易日期按 Asia/Shanghai。
- market data 记录 source_provider；实际上游记录 upstream_provider。
- daily_bars.adjustment_basis 不可缺省地被认为 raw；历史回测必须检查全量数据。
- daily_bars.is_suspended 和涨跌停规则字段可为 NULL/unknown；NULL 表示未知，不表示无限制。

## 6. 迁移规则

新增字段或表：
1. 先修改 ORM model；
2. 新增下一个唯一迁移版本；
3. SQL 尽量幂等，处理 SQLite/PostgreSQL 支持差异；
4. 确保 run_migrations() 只执行 pending 版本；
5. 为迁移增加测试；
6. 本地执行 init_db() 后检查 pending_versions()；
7. 同步更新本文档。

禁止修改已发布的旧 migration 内容、只在开发数据库手工 ALTER TABLE、把业务状态藏在前端本地状态，或让 Repository 执行业务决策。

## 7. 迁移历史

| Version | 名称 | 主要变化 |
|---|---|---|
| 1 | baseline_schema | 基线模型 |
| 2 | add_source_provider | 行情和筛选来源字段 |
| 3 | add_event_feeds | 事件表 |
| 4 | add_replay_comments_and_live_whitelist | 复盘评论和策略实盘白名单 |
| 5 | add_paper_account_valuation_date | 仿真估值日期 |
| 6 | add_recommendation_snapshots_and_backtest_compare | 推荐快照和回测比较 |
| 7 | add_live_order_broker_id | Broker 订单 ID |
| 8 | add_research_pipeline_runs | 研究流水线报告 |
| 9 | add_actual_upstream_provider | 实际上游字段 |
| 10 | add_backtest_trade_signal_provenance | 回测成交的信号日期/价格 |
| 11 | add_research_snapshot_provenance | 原始口径、入库时间、快照和代码版本追踪 |
| 12 | add_a_share_execution_constraint_metadata | 停牌、涨跌停价和规则来源/版本 |
