# 备份、恢复与代码重建手册

本手册面向数据库故障、源码丢失、迁移失败和误操作恢复。先保护数据，再恢复服务，不要在故障目录上直接覆盖。

## 1. 需要保护的内容

| 内容 | 位置 | 重要性 |
|---|---|---|
| SQLite 数据库 | data/stock_assistant.db 或 DATABASE_URL 指定路径 | 最高 |
| 备份 | data/backups | 最高 |
| 环境变量 | .env | 含 API token、数据库和 LLM 凭据，必须单独安全备份 |
| 源码 | Git 仓库和 commit SHA | 代码恢复依据 |
| 研究快照 | research_data_snapshots 表 | 回测复现的重要输入 |
| 日志 / 审计 | audit_logs、data_quality_issues、sync_jobs | 事故分析 |

不要将 .env、数据库文件和运行数据无审查地提交到公开仓库。

## 2. 备份

通过管理接口：
- POST /api/admin/backup
- GET /api/admin/backup/list

备份逻辑位于 services/notification-service/notification_core/system_ops.py 的 AdminService。SQLite 和非 SQLite 数据源采用不同处理路径；备份返回 marker 和位置等信息。实际运行前要确认 data/backups 有写权限和足够空间。

高价值研究快照应随数据库一起备份，因为仅有 BacktestJob 而没有其 ResearchDataSnapshot，无法复现该任务完整输入。

## 3. 恢复

接口：POST /api/admin/restore，可选 marker 选择备份版本。

恢复前：
1. 停止 API 和会写数据库的任务；
2. 复制当前数据库为事故现场副本；
3. 确认 backup marker 来源和时间；
4. 执行 restore；
5. 重启后运行 init_db() / migration 检查；
6. 检查系统健康、主数据、最近研究流水线、回测任务和订单账本；
7. 对审计和恢复过程做记录。

当前 restore 对非 SQLite 数据源会返回 skipped，不是通用 PostgreSQL 物理恢复方案。PostgreSQL 必须另建 pg_dump / PITR 流程。

## 4. 源码丢失后的恢复

推荐顺序：
1. 获取 Git 仓库和目标 commit；
2. 阅读 docs/README.md、architecture/system_design.md、architecture/repository_map.md；
3. 阅读各领域文档：data、research、trading、platform；
4. 根据 repository_map 的路径恢复模块边界和调用入口；
5. 对照 ORM models 和 migrations 恢复数据库契约；
6. 对照 tests 恢复行为和异常边界；
7. 先恢复可测试的纯逻辑，再恢复服务层、路由和 UI；
8. 运行架构测试、后端测试、migration check、Web build；
9. 对比 Git commit diff，确认没有丢失审计、来源字段和风险门。

优先使用 Git tag / commit / release 或备份分支恢复原实现。本文档是重建辅助，不替代源代码历史。

## 5. 最小启动验收清单

- API /health 返回 ok；
- GET /api/system/status 能返回配置和运行探测；
- 数据库 schema 无 pending migration；
- GET /api/data/jobs 和 /api/data/quality/issues 可读；
- 最新 pipeline 有明确状态；
- 推荐接口不会将过期 quote / 缺失日线视为有效；
- 默认 Broker 仍为 mock；
- Kill Switch 可读取；
- 实盘 capabilities 显示 not ready 时不得强行下单；
- 回测能够拒绝非 raw、历史不足、执行规则未知的输入。

## 6. 事故处理原则

- 不覆盖唯一数据副本；
- 不把 mock 结果写入真实行情 provider 的历史；
- 不为“让页面有数据”而清理质量异常；
- 不手工修改 schema_migrations 来跳过真实迁移；
- 不删除 Kill Switch、订单预览、人工复核或审计日志；
- 不在没有真实券商联调和授权的环境中测试实盘提交。