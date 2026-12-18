from datetime import date

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_pit_coverage_api_reports_missing_snapshots_without_current_master_fallback():
    response = client.get(
        "/api/data/pit-coverage",
        params={"trade_date": date.today().isoformat(), "symbols": "000001,600000"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "insufficient"
    assert payload["requested_count"] == 2
    assert payload["complete_count"] == 0
    assert set(payload["missing_snapshot_symbols"]) == {"000001", "600000"}
