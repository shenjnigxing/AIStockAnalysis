from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.db.models import DailyBar
from app.db.session import SessionLocal
from app.main import app
from strategy_test_utils import promote_strategies_for_acceptance_tests


client = TestClient(app)


def test_phase3_to_phase7_pipeline() -> None:
    system_status = client.get("/api/system/status")
    assert system_status.status_code == 200
    assert system_status.json()["market_data_provider"] == "mock"

    config_check = client.get("/api/system/config-check")
    assert config_check.status_code == 200
    safe_config = config_check.json()
    assert "postgres" not in safe_config and "redis" not in safe_config
    assert "base_url" not in safe_config.get("llm", {})
    assert "model" not in safe_config.get("llm", {})

    # Updating base risk limits must preserve the independent gray-trading controls.
    risk_update = client.post("/api/risk/config", json={
        "max_single_order_amount": 88888,
        "max_position_ratio": 0.25,
        "max_daily_loss": 10000,
        "max_daily_trade_count": 10,
        "min_recommendation_level": "B",
    })
    assert risk_update.status_code == 200
    gray_update = client.post("/api/risk/live-gray/config", json={
        "live_gray_mode_enabled": True,
        "live_auto_submit": False,
        "live_gray_max_notional": 20000,
        "live_gray_whitelist": ["000001"],
        "live_gray_blocklist": [],
    })
    assert gray_update.status_code == 200
    saved_risk = client.get("/api/risk/config").json()["config"]
    assert saved_risk["max_single_order_amount"] == 88888
    assert saved_risk["live_gray_whitelist"] == ["000001"]

    # Data sync bootstrap
    assert client.post("/api/data/sync/master", json={"force_full": False}).status_code == 200
    assert client.post("/api/data/sync/realtime", json={"symbols": ["000001", "600000"]}).status_code == 200

    # Legacy bars without provider provenance are not eligible for a real backtest.
    history_end = date.today()
    history_start = history_end - timedelta(days=1200)
    with SessionLocal() as db:
        for offset in range(25):
            db.add(DailyBar(
                symbol="000001",
                trade_date=history_start + timedelta(days=offset),
                open=10.0,
                high=10.5,
                low=9.5,
                close=10.1,
                volume=1000,
                amount=10100,
            ))
        db.commit()
    missing_history = client.post("/api/backtest/run", json={"name": "missing-history", "symbol": "000001"})
    assert missing_history.status_code == 409
    daily_sync = client.post(
        "/api/data/sync/daily",
        json={"symbols": ["000001"], "start_date": history_start.isoformat(), "end_date": history_end.isoformat()},
    )
    assert daily_sync.status_code == 200
    assert daily_sync.json()["status"] == "completed"
    assert daily_sync.json()["result"]["rows"] >= 21

    # Screener and strategies
    run = client.post("/api/screener/run", json={"mode": "intraday", "filters": {"top_n": 20, "min_change_pct": -5}}).json()
    assert run["status"] == "completed"
    candidates = client.get("/api/candidates/top100").json()["items"]
    assert len(candidates) >= 1

    strategy_list = client.get("/api/strategy/list").json()["items"]
    assert len(strategy_list) >= 20
    eval_res = client.post(
        "/api/strategy/evaluate",
        json={
            "symbol": candidates[0]["symbol"],
            "context": {"quote": {"change_pct": 3.2, "volume": 10000}, "market_state": "bullish"},
        },
    ).json()
    assert len(eval_res["items"]) >= 20

    # A second screener snapshot must not mix historical candidates into one recommendation run.
    second_screen = client.post("/api/screener/run", json={"mode": "intraday", "filters": {"top_n": 20, "min_change_pct": -5}})
    assert second_screen.status_code == 200
    promote_strategies_for_acceptance_tests()

    # Recommendation
    rec_response = client.post("/api/recommendation/run", json={"market_state": "neutral", "llm_enabled": True})
    assert rec_response.status_code == 200
    rec_run = rec_response.json()
    assert "recommendation_run_id" in rec_run
    rec_top = client.get("/api/recommendation/top?limit=200").json()["items"]
    assert len(rec_top) >= 1
    rec_symbols = [row["symbol"] for row in rec_top]
    assert len(rec_symbols) == len(set(rec_symbols))

    # Backtest
    bt_response = client.post("/api/backtest/run", json={"name": "smoke-bt", "symbol": "000001", "start_date": history_start.isoformat(), "end_date": history_end.isoformat(), "initial_cash": 1000000})
    assert bt_response.status_code == 200
    bt = bt_response.json()
    # Upstream daily bars do not include historical limit-rule evidence; the
    # backtest must report degraded instead of presenting unverified fills as valid.
    assert bt["status"] == "degraded"
    assert client.get(f"/api/backtest/report/{bt['job_id']}").status_code == 200

    # Paper trading and risk
    preview = client.post(
        "/api/paper/order/preview",
        json={"symbol": "000001", "side": "buy", "price": 10, "quantity": 100, "recommendation_level": "B"},
    ).json()
    assert preview["decision"] in {"pass", "pass_with_warning", "manual_review_required"}
    order = client.post(
        "/api/paper/orders",
        json={"symbol": "000001", "side": "buy", "price": 10, "quantity": 100, "recommendation_level": "B"},
    ).json()
    assert "order_id" in order
    cancel = client.post(f"/api/paper/orders/{order['order_id']}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["order_id"] == order["order_id"]
    assert client.get("/api/paper/positions").status_code == 200

    # Live trading and kill switch
    enable = client.post("/api/risk/kill-switch/enable", json={"reason": "test"}).json()
    assert enable["enabled"] is True
    live_order = client.post(
        "/api/live/order",
        json={"symbol": "600000", "side": "buy", "price": 11, "quantity": 100, "recommendation_level": "A"},
    ).json()
    assert live_order["status"] in {"rejected", "filled", "accepted"}
    disable = client.post("/api/risk/kill-switch/disable", json={"reason": "test done"}).json()
    assert disable["enabled"] is False
    assert client.get("/api/live/broker/status").status_code == 200

    # Notification, settings, init, replay, admin
    nid = client.post("/api/notifications/test", json={"title": "pipeline", "body": "ok", "dedupe_key": "pipeline-1"}).json()["id"]
    assert nid > 0
    assert client.post("/api/notifications/mark-read", json={"ids": [nid]}).status_code == 200
    assert client.post("/api/settings/update", json={"config_key": "recommendation", "config_value": {"llm_enabled": True}}).status_code == 200
    assert client.get("/api/init/status").status_code == 200
    assert client.post("/api/init/run-step", json={"step": "env_check"}).status_code == 200
    assert client.get("/api/replay/days").status_code == 200
    assert client.get("/api/admin/system-health").status_code == 200

