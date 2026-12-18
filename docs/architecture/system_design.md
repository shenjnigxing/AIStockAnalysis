# System Design

This document describes the architecture the code actually implements.
It is the reference for where a change belongs.

## 1. Design principles

The product rules come first, and they are enforced in code:

1. **Risk before return.** Every order, simulated or live, passes the same
   risk engine. Nothing reaches a broker without a recorded decision.
2. **Simulation before live.** The live channel is a thin adapter on top of
   the same order structures the simulation uses.
3. **Rules over instinct.** Strategies are pluggable, parameterised and
   versioned, so a "feeling" can be turned into a testable rule.
4. **Explainability over black boxes.** A recommendation carries its reasons,
   its risk tags and the counter arguments. The LLM only explains; it never
   produces the score.
5. **No invented data.** When a data provider fails, the system fails closed.
   It never substitutes a synthetic price for a real one, and a backtest
   refuses to run without enough persisted history.

## 2. Layering

The dependency rule is strictly downward. Nothing below ever imports
something above it.

`text
┌──────────────────────────────────────────────────────────────┐
│ apps/web            Next.js UI (server components + PWA)    │  presentation
├──────────────────────────────────────────────────────────────┤
│ apps/api/app        routers, pydantic schemas, DI, errors   │  transport
├──────────────────────────────────────────────────────────────┤
│ services/*          domain logic (9 service packages)       │  domain
├──────────────────────────────────────────────────────────────┤
│ packages/db         ORM models, migrations, repositories    │  persistence
├──────────────────────────────────────────────────────────────┤
│ packages/common     clock, errors, enums, json helpers      │  shared kernel
│ packages/config     the only reader of the environment      │
│ packages/contracts  cross-boundary data shapes              │
│ packages/logger     logging and the audit trail             │
└──────────────────────────────────────────────────────────────┘
`

The rule is machine-checked. `tests/unit/test_architecture.py` fails the
build if a service imports `app.*`, if a package imports a higher layer,
if a wildcard import reappears, if a route handler contains SQL, or if a
deprecated clock call returns.

### Why the models live in packages/db

Originally the ORM models lived in `apps/api/app/db`, which meant the
domain services had to import the HTTP application to reach the database.
That inversion made the services impossible to use or test on their own.
Moving the models into a shared `stock_db` package breaks the cycle:
services depend on the schema, and the schema depends on nothing.

## 3. Directory layout

`text
stock-assistant/
├─ apps/
│  ├─ api/app/
│  │  ├─ api/routes/       # one module per API group
│  │  ├─ api/deps.py       # session, unit of work, API token
│  │  ├─ core/             # settings shim, request context, error handlers
│  │  ├─ db/               # compatibility re-exports of stock_db
│  │  ├─ schemas/          # pydantic request/response models
│  │  ├─ container.py      # the composition root
│  │  └─ main.py           # app factory, middleware, lifespan
│  └─ web/                 # Next.js app router
├─ packages/
│  ├─ common/stock_common/     # clock, errors, enums, json helpers
│  ├─ config/stock_config/     # typed environment settings
│  ├─ contracts/stock_contracts/
│  ├─ logger/stock_logger/     # logging + audit
│  └─ db/stock_db/             # models, session, migrations, repositories
├─ services/
│  ├─ data-ingest/         # AkShare adapter, incremental sync
│  ├─ screener/            # candidate pool and Top100
│  ├─ strategy-engine/     # strategy rules and lifecycle
│  ├─ recommendation-engine/ # fusion, levels, LLM explanation
│  ├─ backtest-engine/     # metrics and equity curve
│  ├─ paper-trading/       # simulation account and matching engine
│  ├─ broker-adapter/      # broker abstraction, mock and placeholder
│  ├─ risk-engine/         # pre-trade policy, kill switch
│  └─ notification-service/ # notifications, settings, wizard, replay, admin
├─ tests/
│  ├─ unit/                # architecture invariants and pure logic
│  └─ e2e/                 # Playwright browser tests
├─ docs/
├─ infra/
├─ data/                   # runtime state: database, backups
└─ pyproject.toml          # one installable distribution
`

The whole repository is a single Python distribution. `pip install -e .`
maps every package to its directory, so `import stock_db`,
`import screener_core` and `import app` all work from anywhere.

## 4. Request path

`text
browser
  │  fetch
  ▼
Next.js server component ──► apps/api/app/api/routes/<group>.py
                                    │  1. pydantic validation
                                    │  2. auth (optional API token)
                                    ▼
                              app.container.<service>(uow)
                                    │  3. domain rules
                                    ▼
                              UnitOfWork ──► repositories ──► stock_db
                                    │  4. transaction + audit
                                    ▼
                              response envelope / error envelope
`

Handlers do three things: validate, delegate, serialise. Every SQL
statement in the system lives in a repository under
`packages/db/stock_db/repositories/`.

### The unit of work

`UnitOfWork` groups every repository that shares one database session. It
is the only object a service receives, so a service can never accidentally
run a query outside a transaction.

`python
class DataSyncService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
`

### Errors

Domain code raises `stock_common.errors.DomainError` subclasses
(`ValidationError`, `NotFoundError`, `ConflictError`,
`UnauthorizedError`, `RiskRejectedError`, `ProviderError`). The HTTP
layer maps them onto status codes and one error envelope:

`json
{"error": {"code": "risk_rejected", "message": "..."}, "request_id": "..."}
`

A request identifier is generated or taken from the `X-Request-ID` header,
returned in the response header and stamped into every audit entry written
during the request.

## 5. Time and the trading day

Every timestamp is naive UTC and is produced by
`stock_common.clock.utcnow()`. Mixing naive and aware datetimes is what
made the original daily counters wrong, so there is exactly one clock.

Business days follow the market timezone:

`python
from stock_common.clock import trading_day, is_trading_session

trading_day()      # the Asia/Shanghai calendar date
is_trading_session()  # inside 09:30-11:30 or 13:00-15:00 CST
`

Using UTC to decide "today" puts every trade placed between 00:00 and
08:00 CST on the previous business day. The risk counters that reset daily
(single-day loss limit, daily trade count) now use the market day.

## 6. Data synchronisation

`text
adapter (AkShare | mock)
   │  rows
   ▼
validate  ── invalid rows ──► data_quality_issues
   │  valid rows
   ▼
upsert on (symbol, trade_date)          # idempotent
   │
   ▼
checkpoint per (job_type, scope_key)    # resumable
`

The provider is explicit. `MARKET_DATA_PROVIDER=akshare` uses the real
endpoints and fails closed on error. `MARKET_DATA_PROVIDER=mock` uses
deterministic fixtures for demos and tests. Every persisted row carries
`source_provider`, so switching providers can never mix two histories in
one screen or one backtest.

## 7. Strategies and recommendations

A strategy turns a market context into a uniform signal:

`text
symbol, strategy_key, hit, score, confidence,
reasons, risk_tags, feature_snapshot, market_fit_score, conflict_tags
`

The registry holds 20 rules across five categories (emotion, trend,
volume-price, fund, event). Each rule scores from a shared feature set, so
a new rule only has to express its own weights.

The recommendation engine consumes exactly one coherent screener snapshot
and one quote snapshot, both from the active provider. Scoring follows the
product specification:

`text
total_score = quant_score - risk_score + llm_score_adjustment
`

Levels are A (act), B (watch), C (research), D (avoid). The LLM may move
the score by at most 4 points, and every LLM failure degrades to a clearly
labelled deterministic fallback.

## 8. Risk and the live channel

`RiskService.evaluate_order` returns a decision, the rules that fired and
the estimated exposure. The levels are:

| Level | Meaning |
| --- | --- |
| `hard_reject` | the order cannot proceed (kill switch, insufficient cash, position limit) |
| `manual_review` | it needs an explicit human acknowledgement |
| `soft_warning` | it proceeds with a warning |
| `monitor_only` | recorded for later review |

Rules cover funds, position concentration, order behaviour, the trading
session, the recommendation level and the loss streak. The kill switch
hard-rejects every order while it is enabled.

The live channel adds a grey-trading mode: a symbol allow-list, a
block-list, a notional cap, an explicit per-strategy allow-list and a
default of manual confirmation. A live order that needs manual review is
parked in `previewed` and never reaches the broker.

The broker is an interface with eight methods. The mock broker simulates
an immediate fill and never contacts a real account. The East Money adapter
is a deliberate placeholder that reports itself as not ready, so the system
refuses to trade rather than failing halfway through.

## 9. Simulation matching

The matching engine implements the documented limit rules:

- a buy fills when `market_price <= limit_price`
- a sell fills when `market_price >= limit_price`
- slippage is applied to the execution price
- buys are rounded to whole board lots

If no market price is available the order stays pending. The simulation
never invents a fill price. Positions, cash and the asset snapshot are
updated together, and the daily P&L is marked against the latest known
price relative to the previous market day.

## 10. Persistence and migrations

Models live in `packages/db/stock_db/models.py`. Migrations are an ordered
tuple in `packages/db/stock_db/migrations.py`; applied versions are
recorded in `schema_migrations`. `init_db()` creates missing tables and
then applies only the pending migrations, so it is safe on every start.

The database defaults to `data/stock_assistant.db` inside the repository.
PostgreSQL is supported through the same `DATABASE_URL` setting.

## 11. Frontend

Next.js App Router with server components. Pages fetch through a single
client in `lib/api.ts`, which applies a timeout and returns a typed
result instead of throwing, so a page can always render its five states:
loading, empty, error, partial error and ready.

Write operations go through `app/api/ops/route.ts`, a thin proxy that
keeps the browser from calling the API cross-origin.

## 12. Testing

| Suite | Location | Purpose |
| --- | --- | --- |
| Architecture | `tests/unit/test_architecture.py` | layering invariants, no SQL in routes, no wildcard imports, one clock |
| Clock and config | `tests/unit/test_clock.py`, `test_config.py` | market day, session phases, portable paths |
| Domain units | `apps/api/tests/test_domain_units.py` | risk rules, matching engine, backtest guard, strategy output, LLM degradation |
| API contract | `apps/api/tests/test_api_contract.py` | error envelope, request id, token enforcement, OpenAPI |
| Acceptance | `apps/api/tests/test_module*_acceptance.py` | one suite per product module |
| Pipeline | `apps/api/tests/test_full_pipeline.py` | data → screen → recommend → backtest → trade → replay |
| End to end | `tests/e2e/smoke.spec.ts` | every page renders, action panels work |

## 13. Known limitations

- The minute-bar adapter reads East Money one-minute candles. Tencent and
  Sina have no minute-bar endpoint in AkShare, so a minute sync against
  those upstreams fails instead of fabricating candles.
- The East Money broker adapter is a skeleton; no private protocol is
  implemented.
- There is no scheduler. Synchronisation runs when the user triggers it.
- Replay has no write-back of the trade result into the recommendation
  snapshot.
- The LLM layer supports a single OpenAI-compatible endpoint.

## 14. Market data sourcing

The AkShare adapter never fabricates a price. Two problems have to be solved
at the same time.

**AkShare renames endpoints.** `stock_zh_a_hist` became
`stock_zh_a_hist_em`, `tool_trade_date_hist_sina` became
`calendar_trade_date_hist_sina`. Every endpoint is resolved by name with a
legacy alias, so a pinned AkShare release cannot break the pipeline.

**Upstreams ban the caller.** East Money's push2 server rate limits an IP
for minutes at a time. The adapter therefore tries three independent
upstreams — eastmoney, sina, tencent — and keeps the first one that answers.
The upstream that served the data is recorded on the sync job and on the
pipeline step.

Each upstream also names its columns differently (Chinese on East Money,
English on Sina and Tencent), so the adapter normalises every frame into one
canonical row shape instead of trusting a single schema.

A failed fetch raises with the per-upstream diagnostics attached. The mock
fixtures are used only when `MARKET_DATA_PROVIDER=mock` is selected
explicitly; a real provider never silently degrades to demo prices.

## 15. The research pipeline

`POST /api/pipeline/run` runs the complete loop in one call.

| Step | What it does |
| --- | --- |
| `master` | synchronise the security master |
| `calendar` | synchronise the trading calendar |
| `realtime` | store the market snapshot |
| `universe` | pick the research universe (watchlist, or the most liquid names) |
| `daily` | download the daily history for the universe only |
| `screener` | build the candidate pool, restricted to the universe |
| `strategies` | evaluate the whole strategy catalogue and summarise the hits |
| `recommendation` | produce the ranked A/B/C/D list |

The universe comes before the history on purpose. The screener restricts
itself to the universe, so the recommendation never ranks a security that
has no price history — which is exactly what made every candidate grade D
before.

Every step records a status, a duration and an error message. A step that
cannot run is marked `failed`, never faked, and the report states whether a
recommendation was actually produced (`completed`, `degraded` or `failed`).
The run is persisted in `research_pipeline_runs`, so the last run survives a
page reload and is shown on the dashboard and the data centre.
