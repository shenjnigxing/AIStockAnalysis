# Stock Assistant (Phase 0)

This repository contains a runnable scaffold for a personal stock analysis and trading assistant, covering Phase 0 baseline and a full mockable pipeline through data, strategy, recommendation, backtest, paper/live trading, risk, notification, settings, init, replay and admin endpoints.

## What is included

- Monorepo-style directory structure aligned with the requirement spec
- FastAPI backend skeleton (`apps/api`)
- Next.js frontend skeleton (`apps/web`)
- Docker Compose stack (`api`, `web`, `postgres`, `redis`)
- Environment variable template (`.env.example`)
- Smoke tests with `pytest` and Playwright placeholders
- Frontend page-state banner (`ready/empty/error/partial_error`) + auto refresh
- Frontend interactive action panels for run/backtest/paper/live operations (field-based forms)
- Basic PWA manifest + service worker registration + app icons
- Data center: AKShare adapter + fallback mock, incremental sync, checkpoint, idempotent upsert
- Scanner + strategy registry + recommendation pipeline
- Backtest engine baseline
- Paper trading matching and risk preview
- Live trading via broker abstraction (`BrokerBase`, `MockBroker`, `EastMoneyAdapter` placeholder)
- Notification, settings, init wizard, replay and admin basics

## Project structure

```text
stock-assistant/
├─ apps/
│  ├─ web/
│  └─ api/
├─ services/
├─ packages/
├─ data/
├─ infra/
└─ tests/
```

Detailed blueprint is available at `docs/architecture/phase0_blueprint.md`.

## Quick start (local)

### Prerequisites

- **Python 3.11.x, 64-bit** for the backend. This matches `apps/api/Dockerfile` (`python:3.11-slim`).
- Node.js and npm for the frontend.
- Run the backend commands from `apps/api`; run the frontend commands from `apps/web` in a **separate terminal**.

> Use Python 3.11 (64-bit) for this branch. Create the virtual environment explicitly with the 3.11 interpreter. Do not reuse a virtual environment created with another Python version or architecture.

### 1. Create the environment file

Run this once from the repository root.

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
cp .env.example .env
```

### 2. Run the backend

**Windows PowerShell**

Check that the Python 3.11 launcher is available:

```powershell
py -3.11 --version
py -0p
```

If Python 3.11 is not installed, install Python 3.11 (64-bit) and open a new terminal. Then, from the repository root:

```powershell
Set-Location apps/api
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
python -c "import sys, platform; print(sys.executable); print(platform.architecture()); print(platform.machine())"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -c "import fastapi, pydantic, pydantic_core; print('fastapi', fastapi.__version__, '| pydantic', pydantic.__version__, '| pydantic-core', pydantic_core.__version__)"
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Before installing dependencies, confirm that `python --version` reports Python 3.11.x and the architecture reports 64bit. If PowerShell blocks activation scripts, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal, then activate the environment again.

**macOS / Linux**

Run from the repository root:

```bash
cd apps/api
python3.11 -m venv .venv
source .venv/bin/activate
python --version
python -c "import sys, platform; print(sys.executable); print(platform.architecture()); print(platform.machine())"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -c "import fastapi, pydantic, pydantic_core; print('fastapi', fastapi.__version__, '| pydantic', pydantic.__version__, '| pydantic-core', pydantic_core.__version__)"
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Confirm that the interpreter is Python 3.11.x and 64-bit before installing dependencies.

### 3. Repair a broken Pydantic Core installation (Windows PowerShell)

If importing `pydantic_core` fails with `No module named 'pydantic_core._pydantic_core'`, run these commands from `apps/api` with the project virtual environment activated:

```powershell
python --version
python -c "import sys, platform; print(sys.executable); print(platform.architecture()); print(platform.machine())"
python -m pip show pydantic pydantic-core
python -m pip install --force-reinstall --no-cache-dir --only-binary=:all: pydantic-core==2.23.4
python -c "import pydantic_core; print(pydantic_core.__version__); print(pydantic_core.__file__)"
python -c "import fastapi, pydantic; print(fastapi.__version__, pydantic.__version__)"
```

The pinned `pydantic-core==2.23.4` is the native-core version required by `pydantic==2.9.2`. The `--only-binary=:all:` option requires pip to install a compatible prebuilt wheel instead of attempting a source build.

If the import still fails, collect diagnostics before changing code:

```powershell
python -m pip debug --verbose
python -m pip check
Get-ChildItem .venv\Lib\site-packages\pydantic_core\
```

Check that the package directory contains a Windows extension file named similar to `_pydantic_core*.pyd`. Also verify that the active interpreter is the expected 64-bit Python 3.11 executable under `apps/api/.venv`. If it is not, remove and recreate the virtual environment with `py -3.11 -m venv .venv`, then reinstall `requirements.txt`.

### 4. Run the frontend

Keep the backend terminal running. Open a **new terminal**, change to the repository root, and run:

```bash
cd apps/web
npm install
npm run dev
```

### 5. Open

- API: `http://localhost:8000/health`
- Web: `http://localhost:3000`

## Quick start (docker)

```bash
cp .env.example .env
docker compose up --build
```

## Tests

Backend smoke tests:

```bash
cd apps/api
pytest
```

Root smoke checks:

```bash
pytest tests/unit
```

Playwright skeleton test:

```bash
npx playwright test tests/e2e/smoke.spec.ts
```

## Implemented API groups

- System: `/health`, `/version`, `/api/system/*`
- Init: `/api/init/*`
- Data center: `/api/data/*`
- Screener/Candidates: `/api/screener/*`, `/api/candidates/*`
- Strategy: `/api/strategy/*`
- Recommendation: `/api/recommendation/*`
- Backtest: `/api/backtest/*`
- Paper trading: `/api/paper/*`
- Risk: `/api/risk/*`
- Live trading: `/api/live/*`
- Notifications: `/api/notifications/*`
- Settings: `/api/settings/*`
- Replay: `/api/replay/*`
- Admin: `/api/admin/*`

## Phase status

- Completed: End-to-end runnable skeleton for all required modules with mock-friendly implementations
- Not yet completed: production-grade adapters, advanced strategy logic, real broker integration, robust migration framework
