# 环境配置手册

## 1. 配置唯一入口

配置模型位于 packages/config/stock_config/settings.py：
- Settings 是 frozen dataclass；
- _build() 负责读取环境变量；
- _load_dotenv() 加载仓库根目录 .env，但不会覆盖已存在的环境变量；
- settings 是进程级配置快照；
- reload_settings() 主要供测试重新构建。

业务服务应 import settings，不应自行读取 os.environ。新增配置项必须同时更新 Settings、_build()、.env.example 和本文档。

## 2. 常用配置项

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| APP_NAME | stock-assistant-api | API 名称 |
| APP_ENV | dev | 环境标记 |
| APP_VERSION | 0.2.0 | 版本 |
| LOG_LEVEL | INFO | 日志等级 |
| API_HOST | 0.0.0.0 | API 监听地址 |
| API_PORT | 8000 | API 端口 |
| WEB_PORT | 3000 | Web 端口 |
| API_BASE_URL | http://api:8000 | Web server 请求 API 的地址 |
| DATABASE_URL | repo/data/stock_assistant.db 的 SQLite URL | 数据库连接 |
| POSTGRES_HOST / POSTGRES_PORT | postgres / 5432 | PostgreSQL 参数 |
| POSTGRES_DB / POSTGRES_USER / POSTGRES_PASSWORD | stock_assistant / stock_user / stock_password | PostgreSQL 凭据 |
| REDIS_HOST / REDIS_PORT | redis / 6379 | Redis 参数；当前不是所有功能都使用 Redis |
| MARKET_DATA_PROVIDER | akshare | 行情适配器，akshare 或 mock |
| BROKER_PROVIDER | mock | Broker 实现 |
| LLM_PROVIDER | mock | mock 或 openai_compat |
| LLM_OPENAI_BASE_URL | https://api.openai.com/v1 | OpenAI 兼容 endpoint |
| LLM_OPENAI_MODEL | gpt-4o-mini | 模型名 |
| LLM_OPENAI_API_KEY | 空 | 模型密钥 |
| MARKET_DATA_UNIVERSE_LIMIT | 50 | 自动研究域容量 |
| MARKET_DATA_REALTIME_LIMIT | 500 | 实时数据处理上限 |
| MARKET_DATA_REQUEST_INTERVAL | 0.35 | 上游请求间隔秒数 |
| MARKET_DATA_WATCHLIST | 空 | 显式研究域，逗号或分号分隔 |
| MARKET_DATA_HISTORY_DAYS | 120 | 历史同步天数 |
| MARKET_TIMEZONE | Asia/Shanghai | 市场时区配置 |
| TRADING_SESSION_ENABLED | false | 是否强制限制交易时段 |
| REQUIRE_MANUAL_ACK | true | 人工确认配置 |
| API_TOKEN | 空 | API 访问令牌 |

完整变量模板以仓库 .env.example 为准。Settings 模型中未定义的环境变量不会自动成为应用配置。**REQUIRE_MANUAL_ACK 虽已在 Settings 中定义并在 .env.example 中给出 true 默认值，但当前订单风控和实盘服务没有读取该字段**，因此不能将它视为已生效的全局强制确认门。

## 3. Provider 行为

MARKET_DATA_PROVIDER：
- akshare：真实行情源路径；不成功则失败，不自动转 mock。
- mock：固定测试数据，仅用于测试或演示。

BROKER_PROVIDER：
- mock：MockBroker，不接触真实账户；
- eastmoney：当前 EastMoneyAdapter not ready，是占位实现。

LLM_PROVIDER：
- mock：确定性本地解释，分数调整 0；
- openai_compat：需要 base URL、model、API key；失败降级为 Mock explanation。

## 4. 数据库路径

默认数据库位于仓库根目录 data/stock_assistant.db。STOCK_ASSISTANT_ROOT 可指定仓库根目录；DATABASE_URL 可覆盖整个连接 URL。

SQLite 文件需要可写目录。容器环境通常在 compose 中把 DATABASE_URL 设置为 PostgreSQL URL。

## 5. API_TOKEN 和公网边界

本机单用户开发可留空。任何绑定公网、局域网共享或反向代理部署都应设置 API_TOKEN，并在反向代理、防火墙和密钥管理中配套处理。

不要将 LLM_OPENAI_API_KEY、API_TOKEN、数据库密码提交到 Git，也不要放进浏览器 bundle。当前 Web /api/ops 代理不自动注入 API_TOKEN，部署前必须完成服务端安全配置。

## 6. 配置修改验证

- 检查 settings 对象（注意不要输出密钥）；
- 检查 GET /api/system/status；
- 检查 GET /api/system/config-check；
- 检查 API 是否读到目标解释器和依赖；
- 切换 provider 后确认 provider filter 没有混用已有数据。