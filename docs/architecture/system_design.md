# 系统架构与设计约束

## 1. 系统定位

AIStockAnalysis 是一个本地优先的 A 股研究平台，覆盖行情同步、候选筛选、策略信号、推荐解释、历史回测、仿真交易、风险控制、券商适配和研究复盘。它是研究与辅助决策工具，不承诺收益。

工程原则：
1. 风险优先：模拟和实盘委托都必须调用统一风险引擎。
2. 仿真优先：默认券商为 Mock；真实券商能力必须通过独立适配器显式实现。
3. 数据可追溯：数据行记录数据提供方和上游，研究任务保存输入快照与来源信息。
4. 不造数据：上游失败、行情不完整、历史不足或执行规则不可验证时，返回失败、降级或拒绝，不伪造行情和成交。
5. 解释优先：候选、策略和推荐保留理由、风险标签、特征快照及审计信息。
6. 层次隔离：HTTP、业务逻辑、数据库和共享基础设施分层，依赖只向下。

## 2. 技术栈

| 层 | 技术 | 主要目录 |
|---|---|---|
| Web | Next.js App Router、React、TypeScript | apps/web |
| HTTP API | FastAPI、Pydantic | apps/api/app |
| 领域服务 | Python 服务包 | services/* |
| ORM / Repository | SQLAlchemy 2.x | packages/db |
| 配置 | dataclass + 环境变量 + .env | packages/config |
| 共享内核 | 时钟、异常、枚举、JSON 工具 | packages/common |
| 审计日志 | logging、请求上下文、审计写入 | packages/logger |
| 外部行情 | AkShare 统一适配层和多个公开上游 | services/data-ingest |
| 数据库 | SQLite 默认，可使用 PostgreSQL | packages/db |

仓库通过根目录 pyproject.toml 将多个源目录安装成一个 Python distribution。开发环境通常执行 pip install -e ".[dev]"，而不是分别安装每个 service。

## 3. 分层依赖规则

~~~text
apps/web
   │ HTTP / Next.js server fetch
   ▼
apps/api/app
   │ 路由、Pydantic 校验、依赖注入、序列化
   ▼
services/*
   │ 业务规则、策略和流程
   ▼
packages/db / common / config / contracts / logger
   │ 持久化、共享能力、配置和审计
   ▼
SQLite / PostgreSQL / 外部数据源
~~~

边界规则：
- apps/api/app/api/routes 只做参数校验、调用服务、序列化；不得写 SQL。
- apps/api/app/container.py 是组合根，负责构建领域服务。
- services/* 只依赖共享包、数据库 UnitOfWork 和允许的领域包；不能导入 app.*。
- packages/* 不依赖 services/* 或 app.*。
- 所有环境变量读取集中在 packages/config/stock_config/settings.py。
- 所有 SQLAlchemy 查询和写入封装在 packages/db/stock_db/repositories。
- 依赖方向与禁用模式由 tests/unit/test_architecture.py 检查。

新增功能应放在最低且合适的层级。不要把业务判断写进路由，也不要为了复用而让 packages 反向依赖 service。

## 4. 一次 HTTP 请求的生命周期

1. FastAPI 收到请求。
2. attach_request_id 中间件从 X-Request-ID 读取请求标识；没有则生成 UUID，并将其放入审计上下文。
3. 根 api_router 执行 require_api_token。只有 API_TOKEN 非空时才强制认证。
4. get_db 创建请求级 SQLAlchemy Session。
5. get_uow 将 Session 包装成 UnitOfWork，暴露业务所需 Repository。
6. 路由使用 app.container 获取服务实例，并调用领域方法。
7. service 通过 UnitOfWork 的 Repository 查询或写入数据。
8. service 控制 commit / rollback 并写审计记录。
9. 路由输出 JSON；异常处理器把 DomainError 映射到统一错误响应。
10. 中间件在响应头返回 X-Request-ID。

错误响应结构以 apps/api/app/core/errors.py 为准，包含 error.code、error.message、request_id；不要在前端依赖 SQLAlchemy 原始异常文本。

## 5. Unit of Work 与事务

UnitOfWork 位于 packages/db/stock_db/repositories/unit_of_work.py。它接收一个 Session，在构造时创建证券主数据、日线、实时行情、同步任务、候选、策略、推荐、回测、仿真、风控、通知、复盘及系统配置等 Repository。

常用接口：
- UnitOfWork.for_session(session)：使用请求生命周期中的 Session。
- UnitOfWork.create()：独立创建 Session。
- commit / rollback / flush / refresh / close：控制事务和对象状态。

领域服务依赖 UnitOfWork，而不是自己创建数据库连接。若一次业务需要多个表一起变化，应在同一 UoW 事务范围内操作。

注意：一些领域方法会主动 commit，例如风险评估会保存 RiskEvent 和 replay record；调用方不能假设 service 调用后事务仍未提交。

## 6. 时间语义

统一时钟位于 packages/common/stock_common/clock.py：
- 数据库存储时间使用 naive UTC，由 utcnow() 生成。
- 市场日期按 Asia/Shanghai 计算，使用 trading_day()。
- 连续竞价窗口为 09:30–11:30、13:00–15:00（中国标准时间）。
- session_phase() 会识别开盘前、上午、午休、下午、闭市和周末。
- 周末由时钟本身识别；交易所节假日需依赖 trading_calendar 表，不可只根据星期推断。

禁止在业务模块直接使用 datetime.utcnow() 或混用 aware/naive 时间戳。跨时区转换只在边界进行。

## 7. 主要业务链路

### 7.1 研究链路

~~~text
证券主数据 / 交易日历 / 实时行情
            │
            ▼
       研究域 Universe
            │
            ▼
       历史日线同步
            │
            ▼
      Screener 候选池
            │
            ▼
       Strategy Registry
            │
            ▼
    Recommendation / Profiles
            │
            ▼
       推荐结果与快照
~~~

标准一键入口是 POST /api/pipeline/run。各步骤持久化状态、耗时、详情和指标。

### 7.2 回测链路

~~~text
active-provider raw daily bars
          │
          ▼
OHLC / history / adjustment gate
          │
          ▼
canonical snapshot JSON + SHA-256
          │
          ▼
next-session-open execution replay
          │
          ▼
A-share constraints + costs + metrics
          │
          ▼
BacktestJob / Report / Trades / Equity
~~~

回测只从研究数据快照执行，不能依赖运行中被后续 upsert 改写的 daily_bars。

### 7.3 交易链路

~~~text
order preview
     │
     ▼
RiskService.evaluate_order
     │
     ├─ reject
     ├─ manual_review_required
     ├─ pass_with_warning
     └─ pass
           │
           ▼
  paper matching or broker adapter
           │
           ▼
      trade / position / asset
           │
           ▼
     replay + audit record
~~~

实盘渠道还需叠加灰度名单、策略白名单、人工确认和 Broker capabilities 检查。

## 8. 服务模块职责

| 模块 | 源码 | 职责 |
|---|---|---|
| 数据接入 | services/data-ingest/data_ingest | AkShare 上游适配、字段标准化、同步任务、质量校验、checkpoint |
| 候选筛选 | services/screener/screener_core | 最新实时快照上的过滤、打分、风险提示 |
| 策略引擎 | services/strategy-engine/strategy_core | 统一技术特征、20 个内置启发式战法、信号持久化 |
| 推荐引擎 | services/recommendation-engine/recommendation_core | 多方案、风险扣分、等级、LLM解释 |
| 研究流水线 | services/research-pipeline/research_core | 编排数据同步、Universe、筛选、策略和推荐 |
| 回测 | services/backtest-engine/backtest_core | 数据快照、回放成交、费用和指标 |
| 仿真交易 | services/paper-trading/paper_trading_core | 限价撮合、现金、持仓和资产账本 |
| 风控 | services/risk-engine/risk_core | 订单统一预检查、人工复核、熔断 |
| 券商适配 | services/broker-adapter/broker_adapter_core | Broker 接口、Mock、实盘状态机 |
| 系统运维 | services/notification-service/notification_core | 通知、设置、初始化、复盘、备份和恢复 |

## 9. 数据来源与信任边界

- MARKET_DATA_PROVIDER=akshare：真实行情路径，适配器按数据类型在 Eastmoney、Sina、Tencent 之间尝试上游。
- MARKET_DATA_PROVIDER=mock：仅用于本地开发、演示和测试。
- source_provider 标识系统选择的数据适配器；upstream_provider 标识实际提供数据的上游。
- daily_bars 保存 adjustment_basis；历史成交回放只接受全部标记为 raw 的数据。
- 日线执行限制字段缺失不一定使 OHLC 同步失败，但会使对应回测成交被阻断。
- Mock Broker 不访问真实券商。当前 EastMoneyAdapter 是 not-ready 占位实现。

## 10. 数据库与迁移

ORM 模型在 packages/db/stock_db/models.py，迁移在 packages/db/stock_db/migrations.py。当前 MIGRATIONS 最新版本为 15。启动时 init_db() 先创建 metadata 中不存在的表，再按 MIGRATIONS 版本顺序执行未应用迁移并写入 schema_migrations。

添加字段时至少修改 ORM model、迁移、Repository、业务 service、API schema、测试和文档。不要只改 models.py。

## 11. 质量门禁

GitHub Actions 工作流为 .github/workflows/quality.yml：
- Python 3.11；
- 安装根目录 editable distribution；
- 执行完整 pytest；
- init_db() 后检查 pending_versions() 为空；
- Node.js 20 安装 Web 依赖并执行 npm run build。

Makefile 另提供 test-unit、test-api、build-web。Playwright 测试在 tests/e2e，按需本地运行。

## 12. 设计边界

当前不是具备完整生产交易资格的自动量化系统：
- 没有实证校准的冲击成本模型；
- 数据源并非所有品种和历史时期都完整提供执行限制数据；
- 回测是单标的、做多、确定性均线动量规则，不是 walk-forward/多因子模型训练平台；
- 科技成长行业/市值、行业轮动和事件驱动方案在相关 PIT 数据接入前不可用；
- Broker 的真实私有协议没有实现；
- 没有后台定时调度器。

这些缺口列在 limitations/current_gaps.md。重构不得用模拟数据或 UI 占位掩盖它们。