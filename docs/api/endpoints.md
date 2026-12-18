# API 分组索引

所有业务接口位于 /api 下；/health 和 /version 是公开探活入口。路由注册以 apps/api/app/api/routes/__init__.py 为准；请求 schema 以 apps/api/app/schemas 为准。

| 功能 | Prefix | 路由源码 |
|---|---|---|
| 系统状态 | /api/system | routes/system.py |
| 市场行情 | /api/market | routes/stock_market.py |
| 数据同步 | /api/data | routes/data.py |
| 初始化 | /api/init | routes/init.py |
| 候选筛选 | /api/screener | routes/screener.py |
| 候选查询 | /api/candidates | routes/candidates.py |
| 策略 | /api/strategy | routes/strategy.py |
| 推荐 | /api/recommendation | routes/recommendation.py |
| 回测 | /api/backtest | routes/backtest.py |
| 仿真 | /api/paper | routes/paper.py |
| 风控 | /api/risk | routes/risk.py |
| 实盘 | /api/live | routes/live.py |
| 通知 | /api/notifications | routes/notifications.py |
| 设置 | /api/settings | routes/settings.py |
| 复盘 | /api/replay | routes/replay.py |
| 管理 | /api/admin | routes/admin.py |
| 流水线 | /api/pipeline | routes/pipeline.py |

## 健康与系统状态

| Method | Path | 说明 |
|---|---|---|
| GET | /health | API 健康探活 |
| GET | /version | 应用版本 |
| GET | /api/system/status | 服务、配置和运行环境摘要 |
| GET | /api/system/environment | Python / 依赖运行环境 |
| GET | /api/system/config-check | LLM 等配置检查 |
| GET | /api/system/data/status | 数据源和行情状态 |

## 市场和数据

| Method | Path | 说明 |
|---|---|---|
| GET | /api/market/overview | 大盘概览 |
| GET | /api/market/{symbol}/chart | 个股图表数据 |
| POST | /api/data/sync/master | 同步证券主数据 |
| POST | /api/data/sync/calendar | 同步交易日历 |
| POST | /api/data/sync/daily | 同步日线 |
| POST | /api/data/sync/minute | 同步分钟线 |
| POST | /api/data/sync/realtime | 同步实时行情 |
| GET | /api/data/jobs | 同步任务列表 |
| GET | /api/data/jobs/{job_id} | 同步任务详情 |
| POST | /api/data/jobs/{job_id}/retry | 重试同步任务 |
| GET | /api/data/quality/issues | 数据质量问题 |

## 筛选、策略和推荐

| Method | Path | 说明 |
|---|---|---|
| POST | /api/screener/run | 运行筛选 |
| GET | /api/screener/presets | 获取筛选预设 |
| POST | /api/screener/presets | 新建预设 |
| POST | /api/screener/presets/{preset_id}/update | 更新预设 |
| GET | /api/screener/candidates/latest | 最新候选 |
| GET | /api/screener/candidates/top100 | 候选 Top100 |
| GET | /api/candidates/latest | 候选查询别名 |
| GET | /api/candidates/top100 | 候选 Top100 查询 |
| GET | /api/strategy/list | 策略目录 |
| GET | /api/strategy/{strategy_key} | 策略详情 |
| POST | /api/strategy/evaluate | 单次/批量策略评估 |
| POST | /api/strategy/toggle | 启停策略 |
| POST | /api/strategy/params/update | 保存参数版本 |
| POST | /api/recommendation/run | 生成综合推荐 |
| GET | /api/recommendation/latest | 最新推荐 |
| GET | /api/recommendation/top | 推荐榜 |
| GET | /api/recommendation/history/list | 历史运行列表 |
| GET | /api/recommendation/history | 历史别名 |
| GET | /api/recommendation/profiles | 多方案榜单 |
| GET | /api/recommendation/{symbol} | 个股推荐 |

## 回测、仿真、风控、实盘

| Method | Path | 说明 |
|---|---|---|
| POST | /api/backtest/run | 运行回测 |
| GET | /api/backtest/jobs | 回测任务 |
| GET | /api/backtest/report/{job_id} | 回测指标 |
| GET | /api/backtest/report/{job_id}/detail | 指标与细分收益曲线 |
| GET | /api/backtest/trades/{job_id} | 成交明细 |
| GET | /api/backtest/equity/{job_id} | 权益曲线 |
| POST | /api/backtest/compare | 两任务比较 |
| POST | /api/paper/order/preview | 仿真委托预检查 |
| POST | /api/paper/orders | 仿真下单 |
| POST | /api/paper/orders/{order_id}/cancel | 撤销仿真委托 |
| GET | /api/paper/orders | 仿真委托 |
| GET | /api/paper/trades | 仿真成交 |
| GET | /api/paper/positions | 仿真持仓 |
| GET | /api/paper/assets | 仿真资产 |
| GET | /api/paper/pnl | 仿真盈亏 |
| GET | /api/risk/config | 风控配置 |
| POST | /api/risk/config | 更新风控配置 |
| GET | /api/risk/live-gray/config | 实盘灰度配置 |
| POST | /api/risk/live-gray/config | 更新灰度配置 |
| GET | /api/risk/status | 当前风险状态 |
| GET | /api/risk/events | 风险事件 |
| POST | /api/risk/kill-switch/enable | 开启熔断 |
| POST | /api/risk/kill-switch/disable | 关闭熔断 |
| POST | /api/live/order/preview | 实盘委托预览 |
| POST | /api/live/order | 实盘委托 |
| POST | /api/live/order/{order_id}/cancel | 撤销实盘委托 |
| GET | /api/live/orders | 实盘委托 |
| GET | /api/live/trades | 实盘成交 |
| GET | /api/live/positions | 实盘持仓 |
| GET | /api/live/assets | 实盘资产 |
| POST | /api/live/sync/account | 同步券商账户 |
| GET | /api/live/broker/status | Broker 状态 |
| GET | /api/live/broker/capabilities | Broker 能力 |

## 平台服务与运维

| Method | Path | 说明 |
|---|---|---|
| POST | /api/pipeline/run | 一键研究 |
| GET | /api/pipeline/latest | 最近流水线 |
| GET | /api/init/status | 初始化状态 |
| POST | /api/init/run-step | 执行初始化步骤 |
| POST | /api/init/finish | 完成初始化 |
| GET | /api/notifications | 通知列表 |
| POST | /api/notifications/mark-read | 标记已读 |
| POST | /api/notifications/test | 测试通知 |
| GET | /api/notifications/settings | 通知偏好 |
| POST | /api/notifications/settings | 更新通知偏好 |
| GET | /api/settings | 系统设置 |
| POST | /api/settings/update | 更新设置 |
| POST | /api/settings/reset-default | 恢复默认设置 |
| GET | /api/replay/days | 有复盘记录的日期 |
| GET | /api/replay/day/{trade_date} | 按日复盘 |
| GET | /api/replay/symbol/{symbol} | 按证券复盘 |
| GET | /api/replay/strategy/{strategy_key} | 按策略复盘 |
| GET | /api/replay/summary/{trade_date} | 按日摘要 |
| GET | /api/replay/export/{trade_date} | CSV / JSON 导出 |
| GET | /api/admin/audit-logs | 审计记录 |
| GET | /api/admin/metrics | 业务指标 |
| POST | /api/admin/backup | 创建备份 |
| GET | /api/admin/backup/list | 备份列表 |
| POST | /api/admin/restore | 恢复备份 |
| GET | /api/admin/system-health | 系统健康 |
| GET | /api/admin/runtime-health | 运行健康 |
| GET | /api/admin/dr/readiness | 灾备准备度 |

## 认证与安全

当 API_TOKEN 非空时，所有 /api 请求要求 Authorization: Bearer 或 X-API-Token。/health 和 /version 不要求 token。API_TOKEN 为空时 API 处于开放模式，只适合可信本机环境。

## 统一错误与请求追踪

- apps/api/app/main.py 生成/透传 X-Request-ID。
- DomainError 统一由 app/core/errors.py 映射。
- 审计上下文会带上 request id。
- Web 写操作通过 apps/web/app/api/ops/route.ts 转发；只接受 /api/ 前缀路径。

前端 safeFetch 会把失败转成 fallback，因此页面必须保留 error 状态，不能把 fallback 空数组理解为服务端确实返回了空结果。