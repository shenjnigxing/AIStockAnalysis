# API Groups

All endpoints live under `/api` except `/health` and `/version`.
Every request body is validated by a pydantic model, and every failure
returns the same envelope:

`json
{
  "error": { "code": "validation_error", "message": "请求参数校验失败", "detail": [] },
  "request_id": "0f3c..."
}
`

| Group | Prefix | Purpose |
| --- | --- | --- |
| system | `/api/system` | runtime status, configuration check, data-source status |
| data | `/api/data` | master / calendar / daily / minute / realtime sync, job history, quality issues |
| init | `/api/init` | resumable initialisation wizard |
| screener | `/api/screener` | scans, presets |
| candidates | `/api/candidates` | latest candidate pool and Top100 |
| strategy | `/api/strategy` | strategy catalogue, evaluation, toggle, parameter versions |
| recommendation | `/api/recommendation` | run pipeline, latest, top, per symbol, history |
| backtest | `/api/backtest` | run, jobs, report, report detail, trades, equity, compare |
| paper | `/api/paper` | preview, place, cancel, orders, trades, positions, assets, pnl |
| risk | `/api/risk` | configuration, grey-trading configuration, status, events, kill switch |
| live | `/api/live` | preview, place, cancel, orders, trades, positions, assets, broker sync, capabilities |
| notifications | `/api/notifications` | list, mark read, test, preferences |
| settings | `/api/settings` | list, update, reset to defaults |
| replay | `/api/replay` | by day, symbol, strategy, summary, CSV/JSON export |
| admin | `/api/admin` | audit log, metrics, backup, restore, health, DR readiness |
| pipeline | `/api/pipeline` | one click research run, last run |

## Authentication

When `API_TOKEN` is set, every `/api` endpoint requires either
`Authorization: Bearer <token>` or `X-API-Token: <token>`.
`/health` and `/version` stay public so a health probe keeps working.
When the token is empty the service runs open, which is only appropriate for
a local single-user installation on a trusted machine. The current state is
reported by `GET /api/system/status` as `auth_enabled`.

## Research pipeline

`POST /api/pipeline/run` executes the complete research loop in one call and
returns one entry per step:

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| `POST` | `/api/pipeline/run` | `{symbols?, market_state, llm_enabled, top_n, lookback_days}` | `{status, provider, universe, steps[], duration_ms}` |
| `GET` | `/api/pipeline/latest` | – | `{has_run, count, items[]}` |

The steps run in this order: `master`, `calendar`, `realtime`, `universe`,
`daily`, `screener`, `strategies`, `recommendation`. Each step reports its own
`status` (`completed` or `failed`), `duration_ms`, `detail` and `metrics`.

The report `status` is `completed` when every step succeeded, `degraded` when
a step failed but a recommendation was still produced, and `failed` when the
run stopped early. A failed step is never replaced by a fabricated result.
