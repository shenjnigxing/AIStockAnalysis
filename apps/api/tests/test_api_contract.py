"""Contract tests for the HTTP layer."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from stock_config.settings import settings

client = TestClient(app)


def test_health_is_public() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_request_id_is_echoed_in_the_response_header() -> None:
    response = client.get("/api/system/status", headers={"X-Request-ID": "rid-contract-1"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "rid-contract-1"


def test_validation_errors_use_the_shared_error_envelope() -> None:
    response = client.post("/api/paper/orders", json={"symbol": "", "side": "hold", "price": -1})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"]
    assert "request_id" in body


def test_unknown_route_uses_the_shared_error_envelope() -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_error"


def test_missing_resource_uses_the_shared_error_envelope() -> None:
    response = client.get("/api/backtest/report/999999")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_error"


def test_config_check_does_not_leak_secrets() -> None:
    body = client.get("/api/system/config-check").json()
    assert "api_key" not in body
    assert "base_url" not in body.get("llm", {})
    assert "model" not in body.get("llm", {})


def test_api_token_is_enforced_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    original = settings.api_token
    object.__setattr__(settings, "api_token", "secret-token")
    try:
        denied = client.get("/api/system/status")
        assert denied.status_code == 401
        assert denied.json()["error"]["code"] == "unauthorized"

        allowed = client.get("/api/system/status", headers={"X-API-Token": "secret-token"})
        assert allowed.status_code == 200

        via_bearer = client.get(
            "/api/system/status", headers={"Authorization": "Bearer secret-token"}
        )
        assert via_bearer.status_code == 200
    finally:
        object.__setattr__(settings, "api_token", original)


def test_openapi_documents_the_endpoints() -> None:
    schema = client.get("/openapi.json").json()
    assert "/api/recommendation/run" in schema["paths"]
    assert "/api/paper/order/preview" in schema["paths"]
    body = schema["paths"]["/api/paper/orders"]["post"]["requestBody"]
    assert body["content"]["application/json"]["schema"]["$ref"]
