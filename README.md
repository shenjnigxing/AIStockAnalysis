# Stock Assistant

A local-first platform for personal stock research, screening, recommendation,
backtesting, simulation and live-trade assistance on the Chinese A-share
market.

> **Risk first, simulation first, rules first, explainability first.**
> This project does not promise profit. It is an engineering tool that makes
> every step of a trading decision reproducible and auditable.

## What it does

- **One-click research pipeline** — a single run syncs the market data, picks
  the research universe, screens it, evaluates the whole strategy catalogue
  and produces the ranked recommendation list, with a per-step report. This
  is the intended entry point of the product.

- **Data centre** — AkShare-backed incremental synchronisation of the
  security master, trading calendar, daily bars, minute bars and realtime
  quotes, with idempotent upserts, resumable checkpoints and recorded data
  quality issues.
- **Market scanner** — a condition engine that turns the latest provider
  snapshot into a ranked candidate pool and a Top100.
- **Strategy centre** — 20 pluggable heuristic rules across emotion, trend,
  volume-price, fund and event categories, with enable/disable state and
  parameter version history. Arbitrary saved parameters do not yet drive the
  scoring formulas.
- **Recommendation engine** — fuses the candidate pool with strategy hits,
  the market state and a risk penalty into an explainable A/B/C/D ranking,
  with an optional LLM explanation and counter arguments.
- **Backtest centre** — reproducible single-symbol backtests over persisted
  daily bars, with 20 performance and risk metrics, an equity curve, trade
  detail and job comparison.
- **Simulation trading** — a limit-price matching engine, positions, cash and
  asset accounting, and a daily P&L marked against the market.
- **Risk centre** — one pre-trade policy for both channels, with a kill
  switch, grey-trading controls and an explainable rejection.
- **Live trading** — a broker abstraction with a mock adapter, manual
  confirmation by default and full audit trail.
- **Notification, settings, initialisation and replay centres**.

## Architecture

The dependency rule is strictly downward, and it is enforced by tests.

`text
apps/web          presentation
apps/api/app      transport: routers, pydantic schemas, DI, error envelope
services/*        domain logic
packages/db       persistence: models, migrations, repositories
packages/common   shared kernel: clock, errors, enums
packages/config   the only reader of the environment
packages/logger   logging and the audit trail
`

Services never import the HTTP application, packages never import services,
and route handlers never contain SQL. See
[docs/architecture/system_design.md](docs/architecture/system_design.md)
for the full design.

## Quick start

### Prerequisites

- Python 3.11 (64-bit)
- Node.js 20 and npm
- Optional: Docker with Compose for the full stack

### 1. Install

`bash
git clone <your-repo-url>
cd AIStockAnalysis

python -m pip install -e ".[dev]"
cd apps/web && npm install && cd ../..
`

The editable install maps every package directory in the monorepo onto the
import path, so `stock_db`, `screener_core`, `risk_core` and `app`
are all importable.

### 2. Configure

`bash
cp .env.example .env
`

`.env` is loaded automatically at start-up. Every value has a working
default, so the system runs without editing anything:

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | `data/stock_assistant.db` | SQLite or PostgreSQL |
| `MARKET_DATA_PROVIDER` | `akshare` | `akshare` for real data, `mock` for fixtures |
| `BROKER_PROVIDER` | `mock` | `mock` never sends a real order |
| `LLM_PROVIDER` | `mock` | `openai_compat` for a real endpoint |
| `API_TOKEN` | *(empty)* | when set, every `/api` call needs the token |
| `REQUIRE_MANUAL_ACK` | `true` | live orders need an explicit confirmation |
| `TRADING_SESSION_ENABLED` | `false` | reject orders outside the auction sessions |
| `MARKET_DATA_UNIVERSE_LIMIT` | `50` | securities analysed by the research pipeline |
| `MARKET_DATA_REALTIME_LIMIT` | `500` | rows kept from one realtime snapshot |
| `MARKET_DATA_REQUEST_INTERVAL` | `0.35` | seconds between upstream requests |
| `MARKET_DATA_HISTORY_DAYS` | `120` | days of daily history per symbol |
| `MARKET_DATA_WATCHLIST` | *(empty)* | explicit research universe, comma separated |

### 3. Run

Two terminals are required. On Windows, use the repository launcher for the API:

`powershell
# terminal 1 - from the repository root
powershell -ExecutionPolicy Bypass -File .\\infra\\scripts\\start_api.ps1

# terminal 2
cd apps/web
npm run dev
`

The Windows launcher selects a repository virtual environment, checks whether
AkShare is importable, configures the monorepo source paths, and uses the
in-process development reloader. Do not use `uvicorn --reload` on Windows:
its spawned worker can fall back to the base Python interpreter and lose the
virtual environment's installed packages.

On macOS/Linux, from the repository root:

`bash
# terminal 1
cd apps/api && python dev_server.py

# terminal 2
cd apps/web && npm run dev
`

- Web: http://localhost:3000
- API: http://localhost:8000/health

To use a specific Python executable on Windows, pass it explicitly:

`powershell
powershell -ExecutionPolicy Bypass -File .\\infra\\scripts\\start_api.ps1 -Python .\\apps\\api\\.venv\\Scripts\\python.exe
`

### 4. First run

Start the API using the same launcher described above. For a one-off run
without source watching, add `-NoReload` on Windows or set
`API_DEV_RELOAD=0` before running `python dev_server.py` on macOS/Linux.

Open the dashboard and press **运行研究流水线** (also on the data centre
page). One click runs: securities master → trading calendar → realtime
snapshot → research universe → daily history → candidate pool → strategy
evaluation → recommendation. Each step reports its own status and duration,
so a degraded upstream is visible instead of silent.

To do it by hand instead: **数据中心 → 同步证券主数据 → 同步日线历史 → 同步实时行情 →
市场扫描器 → 推荐榜单**. The daily history matters: without it the strategies
have no features to evaluate and every candidate is graded D.

Or drive the API directly:

`bash
curl -X POST localhost:8000/api/data/sync/master   -H 'Content-Type: application/json' -d '{}'
curl -X POST localhost:8000/api/data/sync/daily    -H 'Content-Type: application/json' \
     -d '{"symbols":["000001","600000"],"start_date":"2026-01-01","end_date":"2026-12-17"}'
curl -X POST localhost:8000/api/data/sync/realtime -H 'Content-Type: application/json' -d '{"symbols":["000001","600000"]}'
curl -X POST localhost:8000/api/screener/run        -H 'Content-Type: application/json' -d '{"mode":"intraday","filters":{"top_n":20}}'
curl -X POST localhost:8000/api/recommendation/run  -H 'Content-Type: application/json' -d '{"market_state":"neutral"}'
curl -X POST localhost:8000/api/pipeline/run        -H 'Content-Type: application/json' -d '{"market_state":"neutral","top_n":20}'
`


## 技术文档

完整实现文档已按模块拆分，入口见 [docs/README.md](docs/README.md)。

重点文档：
- [系统架构与代码地图](docs/architecture/system_design.md) · [代码定位地图](docs/architecture/repository_map.md)
- [行情接入与数据质量](docs/data/market_data.md) · [研究流水线](docs/research/pipeline.md)
- [筛选器](docs/research/screener.md) · [策略引擎](docs/research/strategies.md) · [推荐引擎](docs/research/recommendations.md)
- [回测审计](docs/research/backtesting.md) · [API 参考](docs/api/endpoints.md)
- [数据库 Schema](docs/schemas/overview.md) · [开发运行](docs/runbooks/dev_runbook.md)
- [测试体系](docs/quality/testing.md) · [恢复手册](docs/runbooks/recovery.md)

## Docker

`bash
cp .env.example .env
docker compose up --build
`

The stack runs the API on PostgreSQL, the web app, PostgreSQL and Redis.

## Tests

`bash
make test          # unit tests, API tests and the web production build
make test-unit     # architecture invariants and pure logic
make test-api      # API, domain and acceptance suites
cd apps/web && npm run build
npx playwright test # browser end-to-end tests
`

The API suite covers one acceptance file per product module plus a full
pipeline test that runs data → screen → recommend → backtest → trade →
replay in one go. The architecture suite fails the build if the layering
rules are broken.

## Project layout

`text
apps/api/       FastAPI application
apps/web/       Next.js application
packages/       shared kernel: common, config, contracts, logger, db
services/       ten domain service packages
tests/          unit and end-to-end suites
docs/           architecture, API, schema and runbook documentation
infra/          docker, nginx and bootstrap scripts
data/           runtime state: database and backups
`

## Safety notes

- The system never fabricates market data. If AkShare fails, the job fails
  and records why.
- A formal backtest requires at least 756 persisted raw daily bars by default.
  Unknown historical suspension / price-limit metadata blocks affected fills
  and can mark the job degraded; the system never fabricates those rules.
- The LLM does not replace the quant score or place orders. The current
  OpenAI-compatible explainer can adjust the final blended score by at most
  +/-4; the Mock explainer always returns zero adjustment.
- The mock broker never contacts a real account. The East Money adapter is a
  placeholder that reports itself as not ready.
- Kill switch, grey-trading limits and rule-triggered manual review guard
  the live channel. A universal mandatory acknowledgement setting is present
  in configuration but is not yet enforced by the current order path.
- Set `API_TOKEN` if the service is reachable beyond your own machine.

## Licence

MIT
