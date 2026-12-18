# 平台运维：通知、设置、初始化、复盘和管理

## 1. 代码组成

主文件：services/notification-service/notification_core/system_ops.py  
API 路由：notifications.py、settings.py、init.py、replay.py、admin.py。

一个 service 文件包含多个相对独立的运维服务类：
- NotificationService；
- SettingsService；
- InitWizardService；
- ReplayService；
- AdminService。

重构时应先检查所有路由和 container factory，不能只移动类而遗漏依赖注入或旧导入路径。

## 2. 通知中心

NotificationService：
- list(unread_only, limit)：按最新创建时间查询；
- create(source_type, level, title, body, dedupe_key)：若 dedupe_key 已存在则返回既有通知，避免重复告警；否则写入 Notification 和审计；
- mark_read(ids)：逐条置为 read，返回实际标记数量。

API：
- GET /api/notifications?unread_only=true|false
- POST /api/notifications/mark-read
- POST /api/notifications/test
- GET /api/notifications/settings
- POST /api/notifications/settings

当前站内通知模型已实现；邮件设置/外部渠道开关是否真正发送，要以实际通知 provider 为准，不能仅凭设置项存在宣称邮件已投递。

## 3. 用户设置

SettingsService 从 SystemConfig 读取配置：
- get_all()；
- update(config_key, config_value)；
- reset_default()。

通知偏好和推荐偏好等存为 JSON 配置。环境级密钥和数据库连接参数不应通过普通用户设置接口回显或存储。

API：
- GET /api/settings
- POST /api/settings/update
- POST /api/settings/reset-default

## 4. 初始化向导

InitWizardService.STEPS 定义初始化步骤。status() 返回 done / missing / finished 等进度；run_step(step) 执行具体步骤；finish() 结束向导。

API：
- GET /api/init/status
- POST /api/init/run-step
- POST /api/init/finish

向导状态不等于所有真实数据源都已可用；步骤完成应与实际同步任务结果对应。

## 5. 复盘中心

ReplayService 按日期、证券、策略读取 ReplayRecord。记录由推荐、风险、仿真订单和实盘委托等服务产生。

API：
- GET /api/replay/days
- GET /api/replay/day/{trade_date}
- GET /api/replay/symbol/{symbol}
- GET /api/replay/strategy/{strategy_key}
- GET /api/replay/summary/{trade_date}
- GET /api/replay/export/{trade_date}?format=csv|json

按日接口支持 source_type、recommendation_level、outcome、symbol、strategy_key 筛选。

ReplayRecord.record_json 中应保留来源类型、策略、推荐等级和动作 payload。新增可审计业务事件时，应评估是否需要写 ReplayRecord；不要只在日志写一条就失去可查询结构化记录。

## 6. 管理、备份和恢复

AdminService 提供：
- audit_logs()；
- metrics()；
- runtime_health()；
- disaster_recovery_readiness()；
- backup() / list_backups() / restore(marker)。

SQLite 备份保存在 data/backups。当前 restore 对非 SQLite 数据源返回 skipped，不是通用 PostgreSQL 物理恢复方案。生产 PostgreSQL 必须建立独立 pg_dump / PITR 计划。

API：
- GET /api/admin/audit-logs
- GET /api/admin/metrics
- POST /api/admin/backup
- GET /api/admin/backup/list
- POST /api/admin/restore
- GET /api/admin/system-health
- GET /api/admin/runtime-health
- GET /api/admin/dr/readiness

## 7. 审计与运维安全

- 关键配置变更要记录 AuditLog；
- 恢复前保留事故现场数据库副本；
- 备份路径和 marker 不要接受任意用户文件路径；
- 运行健康状态要与实际 DB / backup 检查结果对应；
- 不要将包含 token、API key、数据库密码的原始配置写入 AuditLog；
- 恢复流程需停止并发写入服务。