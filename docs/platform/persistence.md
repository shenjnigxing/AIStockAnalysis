# 持久化、Repository 与迁移

## 1. 代码位置

- ORM models：packages/db/stock_db/models.py
- Base：packages/db/stock_db/base.py
- Session / engine：packages/db/stock_db/session.py
- migrations：packages/db/stock_db/migrations.py
- Repository：packages/db/stock_db/repositories/
- UnitOfWork：packages/db/stock_db/repositories/unit_of_work.py

## 2. 数据访问约束

服务层依赖 UnitOfWork，不直接构造 SQLAlchemy engine。Repository 封装常用查询、排序、upsert 和状态更新。API 层通过 get_db 和 get_uow 获取 request-scoped Session / UoW。

典型调用：
1. get_session_factory() 创建 Session；
2. get_db yield Session；
3. get_uow 将 Session 包装为 UnitOfWork；
4. route 调用 container service；
5. service 通过 Repository 操作 ORM；
6. service 决定 commit / rollback；
7. request 完成时 Session close。

若要从后台任务或脚本独立使用 service，需显式创建和关闭 UoW，不能重用已关闭的请求 Session。

## 3. 事务语义

UnitOfWork 暴露：
- flush()：将 pending ORM 状态发往 DB，仍可继续事务；
- commit()：提交当前事务；
- rollback()：回滚；
- refresh()：刷新 ORM 对象；
- close()：关闭 Session。

部分 service 会在内部提交。例如数据同步 job start/end 会单独 commit；RiskService.evaluate_order 会提交 RiskEvent 和 replay record；上层 route 不能假设整个 HTTP 请求只有一次 commit。

涉及多表原子性的改动要确认提交点。如果 service 先 commit 再发生第二阶段异常，恢复和补偿必须明确。

## 4. Provider 隔离

行情 repository 查询通常要求传 active provider：
- daily_bars 按 symbol + source_provider + date range；
- realtime_quotes 按 symbol + source_provider；
- screener_runs 按 source_provider。

禁止只按 symbol 查询后把 mock 与 akshare 行情混为一体。若新增 provider 维度字段，需检查唯一键是否需要调整。

## 5. 迁移策略

当前 migrations.py 最新版本 12。每个迁移有唯一 version/name 和 up(connection) 操作，执行后写入 schema_migrations。

新增 migration：
1. 模型先明确 nullable/default/server_default；
2. 编写下一个版本的迁移，不修改已应用迁移；
3. 处理 SQLite 的 ALTER TABLE 能力限制；
4. 对已有记录定义可解释的 backfill 默认值，未知值应明确 unknown/NULL；
5. 增加迁移前后测试；
6. 本地执行 init_db()；
7. 执行 pending_versions()，确认为空；
8. 更新 schemas/overview.md。

## 6. 模型设计注意点

- 日期和时间分开：交易日用 Date，UTC 时间戳用 DateTime。
- 所有数据库 DateTime 用 naive UTC。
- JSON 内容以 Text 保存时，应使用 stock_common.json_utils 序列化和读取。
- 有唯一业务身份的数据必须设置 UniqueConstraint。
- 执行约束与来源字段缺失必须保留 NULL/unknown，而不是默认为安全状态。
- 可复现实验必须保存数据快照或可追溯输入版本。

## 7. 数据恢复和复现

BacktestJob 通过 ResearchDataSnapshot 引用内容寻址的输入数据。只保留 daily_bars 的最新行情不足以复现历史任务，因为其行可能被后续同步 upsert 覆盖。

重要审计数据包括：
- sync_jobs / sync_checkpoints / data_quality_issues；
- strategy_runs / strategy_signals；
- recommendation_runs / recommendation_snapshots；
- research_data_snapshots / backtest_jobs / backtest_reports；
- risk_events / audit_logs / replay_records；
- paper_* / live_* 订单账本和资产快照。

备份要覆盖完整数据库和环境配置备份（凭据另行保管），不能只导出行情表。