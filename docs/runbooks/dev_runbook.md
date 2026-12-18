# Dev Runbook

## 1. Install

`bash
pip install -e ".[dev]"          # from the repository root
cd apps/web && npm install
`

The editable install makes every package root importable. Without it, the
conftest bootstrap adds the same paths for the test run only.

## 2. Configure

`bash
cp .env.example .env
`

`stock_config` loads `.env` automatically. The defaults are portable: the
database lives at `data/stock_assistant.db` inside the repository.

## 3. Run

`bash
cd apps/api && python -m uvicorn app.main:app --reload --port 8000
cd apps/web && npm run dev
`

- API: http://localhost:8000/health
- Web: http://localhost:3000

## 4. Test

`bash
make test                 # unit + api tests + web build
make test-unit            # architecture and pure logic tests
make test-api             # API, domain and acceptance tests
cd apps/web && npm run build
npx playwright test        # end-to-end browser tests
`

## 5. Common problems

| Symptom | Cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError: stock_db` | the distribution is not installed | run `pip install -e ".[dev]"` |
| `PageNotFoundError` during `npm run build` | a stale `.next` cache | remove `apps/web/.next` and rebuild |
| every market query returns nothing | `MARKET_DATA_PROVIDER=akshare` but AkShare cannot reach the network | check the network, or switch to `mock` for a demo |
| the replay centre is empty | the pipeline has not run yet | run data sync, the screener and the recommendation pipeline |
| `409` from the backtest endpoint | fewer than 21 daily bars for the symbol and provider | sync the daily history first |
| `AkShare 未安装或不可用` although AkShare is installed | the API runs on the base interpreter, usually because of `uvicorn --reload` on Windows | start it with `infra/scripts/start_api.ps1`; check `GET /api/system/status` → `runtime` |
| the research pipeline fails on `daily` | the upstream is rate limited (East Money bans bursts for minutes) | lower `MARKET_DATA_UNIVERSE_LIMIT`, raise `MARKET_DATA_REQUEST_INTERVAL`, and retry |
| every candidate is graded D | the daily history is missing for the universe | the pipeline syncs the history itself; for a manual run sync the daily bars first |
