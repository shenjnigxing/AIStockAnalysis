"""Contract tests for the one click research pipeline."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

EXPECTED_STEPS = {
    "master",
    "calendar",
    "realtime",
    "universe",
    "daily",
    "screener",
    "strategies",
    "recommendation",
}


def test_pipeline_run_executes_every_step() -> None:
    response = client.post("/api/pipeline/run", json={"market_state": "neutral", "top_n": 10})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    steps = {step["step"]: step for step in body["steps"]}
    assert set(steps) == EXPECTED_STEPS
    assert all(step["status"] == "completed" for step in body["steps"])
    assert body["completed_steps"] == len(EXPECTED_STEPS)
    assert body["failed_steps"] == 0


def test_pipeline_run_produces_a_research_universe_without_duplicates() -> None:
    body = client.post("/api/pipeline/run", json={"top_n": 5}).json()
    universe = body["universe"]
    assert universe
    assert len(set(universe)) == len(universe)


def test_pipeline_run_accepts_an_explicit_universe() -> None:
    body = client.post("/api/pipeline/run", json={"symbols": ["000001", "600000"], "top_n": 5}).json()
    assert set(body["universe"]) == {"000001", "600000"}


def test_pipeline_latest_exposes_the_last_run() -> None:
    client.post("/api/pipeline/run", json={"top_n": 5})
    body = client.get("/api/pipeline/latest").json()
    assert body["has_run"] is True
    assert body["count"] == 1
    assert body["items"][0]["steps"]


def test_pipeline_rejects_an_invalid_payload() -> None:
    response = client.post("/api/pipeline/run", json={"market_state": "euphoric"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_pipeline_rejects_an_out_of_range_top_n() -> None:
    response = client.post("/api/pipeline/run", json={"top_n": 5000})
    assert response.status_code == 422
