# 测试体系、CI 与验收规则

## 1. 测试分层

| 类型 | 路径 | 重点 |
|---|---|---|
| 架构单元测试 | tests/unit/test_architecture.py | 依赖层次、禁止路由 SQL、时钟用法、导入边界 |
| 纯逻辑单元测试 | tests/unit | clock、配置、行情标准化、推荐方案、运行环境探测 |
| API 测试 | apps/api/tests | 路由契约、请求校验、错误响应、认证、各模块验收 |
| 集成测试 | tests/integration | 行情同步、数据流和数据库组合行为 |
| E2E | tests/e2e | Playwright 页面与基础交互 |

## 2. 运行命令

仓库根目录：
~~~bash
python -m pip install -e ".[dev]"
python -m pytest tests/unit -q
cd apps/api && python -m pytest tests -q
cd apps/web && npm ci && npm run build
npx playwright test
~~~

Makefile 提供 test-unit、test-api、build-web 和 test。根目录 make test 组合 test-unit、test-api 和 Web build。

## 3. CI 实际工作内容

.github/workflows/quality.yml：
1. push / pull_request 针对 main 和 codex/alibaba-nav-algo-upgrade；
2. Python 3.11，APP_ENV=test，MARKET_DATA_PROVIDER=mock，BROKER_PROVIDER=mock，LLM_PROVIDER=mock；
3. 安装 apps/api/requirements.txt；
4. 安装根目录 editable distribution；
5. 执行 python -m pytest -q；
6. 调用 init_db() 并断言 pending_versions() 为空；
7. Node.js 20 执行 npm ci 与 npm run build。

CI 当前没有自动运行 Playwright、外网行情验收或真实券商测试。

## 4. 核心回归场景

### 数据
- 上游异常、空响应、字段无效；
- OHLC NaN / Inf / 非正数 / 区间错；
- 重复日期；
- 已知交易日历开市日缺失；
- PIT 快照重复写入幂等、冲突写入拒绝；
- PIT source_as_of_date 与 trade_date 不一致；
- 事件 as-of 查询排除未来/发布时间缺失记录；
- 失败不能推进 checkpoint；
- provider 隔离和上游来源记录；
- 执行限制元数据缺失时保留 OHLC 但禁止回测成交。

### 推荐
- 无效和过期实时行情；
- 日线不足、过期、排序错误；
- 风险标签中文化；
- 日振幅窗口一致；
- 核心战法 hit 准入；
- 未通过 Walk-forward + sealed holdout 的策略不得参与推荐加权；
- validation_status 缺失或非 passed 时 fail closed；
- 推荐候选必须命中至少一项已晋级策略；
- 方案评分低于 60 分或合格标的少于 2 只时不生成榜单；
- PIT 股票池缺少交易日快照时 coverage=insufficient，不从当前 StockMaster 回填；
- 事件发布时间缺失或晚于决策时点时不进入 as-of 查询；
- 缺少行业/市值/事件数据不伪造方案结果；
- LLM 缺 key、超时、无效 JSON 回退。

### 回测
- 756 根默认门槛；
- raw only；
- 快照哈希不一致拒绝；
- t 收盘信号只能 t+1 开盘成交；
- 最后一根 bar 不强制平仓；
- 停牌、涨跌停未知阻断；
- T+1；
- 100 股整手；
- 流动性历史不足和参与率上限；
- 成本参数和版本进入 report。

### 交易
- Kill Switch；
- 现金不足、持仓不足；
- 仿真限价买卖条件；
- 缺少市场价不撮合；
- 实盘人工复核；
- REQUIRE_MANUAL_ACK 未确认时 LiveTradingService 保持 previewed，且不调用 broker.place_order；确认后仅进入 MockBroker 测试提交路径；
- Broker not-ready 不得提交；
- Replay/Audit 记录与订单状态一致。

## 5. 架构验收要求

任何 service 新增依赖前，先执行 tests/unit/test_architecture.py。禁止：
- routes 直接创建 SQLAlchemy query；
- services import app；
- packages import services；
- star imports；
- 业务层自行创建第二套时钟；
- 越过 UnitOfWork 直接访问数据库 session 做跨层业务写入。

## 6. CI 失败定位

- api-tests 失败：先读具体 pytest 节点与失败栈，区分逻辑、fixture、DB migration 和环境依赖。
- schema 检查失败：检查模型是否有未写 migration 或 migration 顺序错误。
- web-build 失败：先看 TS 类型错误，其次看 Next server/client component 边界。
- npm ci 中的 audit advisory 与 build failure 是两类问题，不能把安全公告当作构建错误。

## 7. 交付声明口径

- “本地通过”只能在目标本机实际执行后声明。
- “CI 通过”必须引用对应 commit SHA 与 Actions run。
- 后端测试通过不等于前端构建通过。
- Mock 测试不证明真实上游可用。
- 代码合并不等于生产行情和真实券商验收。

### Walk-forward 来源与执行证据

- 缺少/格式错误的源快照 SHA-256、代码提交 SHA、策略版本或成本模型版本时拒绝生成验证报告；
- 样本外评估 execution_constraints_verified 缺失或 false 时拒绝验证；
- 成本假设为负数、非有限值或胜率超出 0–1 时拒绝验证；
- 晋级门禁独立复核来源证明和每折/最终执行限制状态。
