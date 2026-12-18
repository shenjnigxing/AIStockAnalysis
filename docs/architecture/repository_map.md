# 仓库代码地图

本文给出“从功能到代码”的定位路线。代码文件路径优先于页面名称；新增模块要同步更新本表。

## 根目录

| 路径 | 职责 |
|---|---|
| README.md | 项目概览、安装和启动摘要 |
| pyproject.toml | Python distribution、依赖和包目录映射 |
| Makefile | 安装、测试、构建、开发启动命令 |
| .env.example | 环境变量模板 |
| docker-compose.yml | API、Web、PostgreSQL、Redis 容器编排 |
| .github/workflows/quality.yml | GitHub Actions 质量检查 |
| apps/ | API 和 Web 两个应用 |
| services/ | 领域服务 |
| packages/ | 共享内核、配置、契约、数据库和日志 |
| tests/ | unit、integration、e2e 测试 |
| infra/ | 容器辅助文件、Nginx、Windows 启动与行情验证脚本 |
| data/ | 运行时 SQLite 数据库和备份目录 |
| docs/ | 架构、领域、接口、运行和恢复手册 |

## API 应用

| 路径 | 职责 |
|---|---|
| apps/api/app/main.py | FastAPI 实例、lifespan、middleware、health/version |
| apps/api/app/container.py | composition root，构建领域 service |
| apps/api/app/api/routes/__init__.py | API 路由注册和统一 token dependency |
| apps/api/app/api/deps.py | request-scoped Session、UnitOfWork、API Token |
| apps/api/app/api/routes/*.py | 按功能拆分的 HTTP handlers |
| apps/api/app/schemas/*.py | Pydantic 请求模型 |
| apps/api/app/core/errors.py | DomainError 到 HTTP 错误响应映射 |
| apps/api/app/core/request_context.py | request id 上下文 |
| apps/api/app/db/* | 历史兼容 re-export，不是新的 ORM 主位置 |
| apps/api/app/services/* | 旧服务导入路径的兼容层，实际实现位于 services/* |

## Web 应用

| 路径 | 职责 |
|---|---|
| apps/web/app/layout.tsx | 全局 Layout |
| apps/web/app/components/app-shell.tsx | 主导航与页面框架 |
| apps/web/app/components/research-pipeline-panel.tsx | 一键研究交互 |
| apps/web/app/components/market-overview.tsx | 市场概览组件 |
| apps/web/app/components/stock-chart.tsx | 个股行情图表 |
| apps/web/app/components/api-action-fields-form.tsx | 通用 API 操作表单 |
| apps/web/app/components/page-state-banner.tsx | 页面状态提示 |
| apps/web/app/api/ops/route.ts | 浏览器写操作的同源 API 代理 |
| apps/web/lib/api.ts | 后端请求、超时和 fallback |
| apps/web/lib/types.ts | 前端接口类型 |
| apps/web/app/globals.css | 全局和各页面样式 |

页面：/ 首页；/dashboard 总览；/data-center 数据中心；/scanner 市场扫描器；/strategies 战法中心；/recommendations 推荐榜；/stock/[symbol] 个股详情；/backtests 回测；/paper-trading 仿真；/live-trading 实盘；/portfolio 持仓；/risk-center 风控；/replay 复盘；/notifications 通知；/settings 设置；/init 初始化；/login 登录入口。

## 领域服务源码

### 行情和研究

- services/data-ingest/data_ingest/market_data.py：AkShare import、上游注册表、接口别名、列名映射、行情抓取和标准化。
- services/data-ingest/data_ingest/data_sync.py：同步任务、数据验证、checkpoint、质量问题。
- services/screener/screener_core/screener.py：候选池过滤和基础分。
- services/strategy-engine/strategy_core/strategy_engine.py：特征构建、20 个策略打分器、StrategyRegistry。
- services/strategy-engine/strategy_core/strategy_service.py：定义初始化、启停、参数版本、信号持久化。
- services/recommendation-engine/recommendation_core/profiles.py：独立偏好方案和准入规则。
- services/recommendation-engine/recommendation_core/recommendation.py：综合推荐、风险扣分、A/B/C/D 等级、快照和回放记录。
- services/recommendation-engine/recommendation_core/llm_explainer.py：Mock 和 OpenAI-compatible 解释。
- services/recommendation-engine/recommendation_core/data_quality.py：quote、日线和振幅质量门槛。
- services/research-pipeline/research_core/pipeline.py：一键研究流程编排。

### 回测和交易

- services/backtest-engine/backtest_core/backtest.py：历史快照、回放成交、费用、绩效指标。
- services/paper-trading/paper_trading_core/paper_trading.py：模拟限价撮合、账户、持仓、资产。
- services/risk-engine/risk_core/risk.py：统一订单风控和熔断。
- services/broker-adapter/broker_adapter_core/broker.py：BrokerBase、MockBroker、EastMoneyAdapter。
- services/broker-adapter/broker_adapter_core/live_trading.py：实盘 preview/place/cancel 和券商账户同步。

### 平台运维

services/notification-service/notification_core/system_ops.py：通知、设置、初始化向导、复盘、备份/恢复、运行健康和 DR readiness。

## 持久化与共享包

| 路径 | 职责 |
|---|---|
| packages/db/stock_db/models.py | SQLAlchemy ORM 全量模型 |
| packages/db/stock_db/migrations.py | 有序数据库迁移（当前版本 12） |
| packages/db/stock_db/session.py | engine 和 session factory |
| packages/db/stock_db/repositories/unit_of_work.py | 统一 Repository 入口和事务对象 |
| packages/db/stock_db/repositories/market.py | 主数据、日线、分钟、实时行情与交易日历 |
| packages/db/stock_db/repositories/screener.py | 筛选运行和候选 |
| packages/db/stock_db/repositories/strategy.py | 策略定义、参数和信号 |
| packages/db/stock_db/repositories/recommendation.py | 推荐结果与快照 |
| packages/db/stock_db/repositories/backtest.py | 回测任务、快照、报告、成交和权益曲线 |
| packages/db/stock_db/repositories/trading.py | 仿真和实盘订单、成交、持仓、资产 |
| packages/common/stock_common/clock.py | 市场时钟 |
| packages/common/stock_common/errors.py | DomainError |
| packages/common/stock_common/json_utils.py | 安全 JSON 序列化 |
| packages/config/stock_config/settings.py | 配置唯一读取入口 |
| packages/logger/stock_logger/audit.py | 审计记录和 request id |

## 按改动目标定位

| 需求 / 故障 | 第一入口 | 继续向下追踪 |
|---|---|---|
| 行情字段错位 | market_data.py | 上游列名映射、adapter tests、data_sync.py |
| 同步不完整但状态成功 | data_sync.py | checkpoint、SyncJob status、data tests |
| 候选榜不稳定 | screener.py | market quote repository、daily bars |
| 指标不一致 | strategy_engine.py / recommendation data_quality.py | profiles.py、recommendation.py |
| 关闭的战法仍在评分 | strategy_service.py / RecommendationService._enabled_strategy_keys | strategy_definitions Repository |
| 推荐结果不解释 | profiles.py / recommendation.py | API serializer、Web page |
| 回测出现未来函数 | backtest.py | pending_order、signal_date、trade_time tests |
| 回测收益异常 | backtest.py | raw adjustment gate、costs、execution restrictions |
| 模拟资产不平 | paper_trading.py | matching、_recalc_account、trading Repository |
| 实盘请求意外下发 | risk.py + live_trading.py | Broker capabilities、manual ack、Kill Switch |
| API 认证问题 | deps.py | settings.api_token、route registry |
| 页面显示旧数据 | web/lib/api.ts | API cache/no-store、page fetch、auto refresh |
| 数据库升级失败 | migrations.py | models.py、pending_versions、迁移测试 |

## 可执行重构前检查

- 搜索所有调用方，不只修服务类。
- 确认前端 TypeScript 类型、Pydantic schema、ORM model 和 repository 字段一致。
- 检查 tests/unit/test_architecture.py 的依赖边界。
- 检查是否破坏 source_provider 隔离、审计、replay 和 request id。
- 数据库新增字段必须加迁移，不能只改 models.py。