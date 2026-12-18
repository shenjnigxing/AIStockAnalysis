# Stock Assistant - developer tasks
#
# Every target is portable: no machine specific interpreter paths.

PYTHON ?= python3
PIP := $(PYTHON) -m pip
API_DIR := apps/api
WEB_DIR := apps/web

.PHONY: help install install-api install-web test test-unit test-api build-web dev-api dev-web clean

help:
	@echo "Stock Assistant"
	@echo ""
	@echo "  make install      Install the backend distribution and web dependencies"
	@echo "  make test         Run the unit and API test suites, then build the web app"
	@echo "  make test-unit    Run the architecture and pure-logic tests"
	@echo "  make test-api     Run the API and domain test suite"
	@echo "  make build-web    Build the Next.js production bundle"
	@echo "  make dev-api      Start the FastAPI development server"
	@echo "  make dev-web      Start the Next.js development server"
	@echo "  make clean        Remove build artefacts and caches"

install: install-api install-web

install-api:
	$(PIP) install -e ".[dev]"

install-web:
	cd $(WEB_DIR) && npm install

test: test-unit test-api build-web

test-unit:
	$(PYTHON) -m pytest -q tests/unit

test-api:
	cd $(API_DIR) && $(PYTHON) -m pytest -q tests

build-web:
	cd $(WEB_DIR) && npm run build

dev-api:
	cd $(API_DIR) && $(PYTHON) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-web:
	cd $(WEB_DIR) && npm run dev

clean:
	rm -rf $(WEB_DIR)/.next .pytest_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
