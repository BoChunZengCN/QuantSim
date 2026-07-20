from fastapi.testclient import TestClient

from quantsim.main import create_app


def cn_order(quantity: str = "100") -> dict[str, str]:
    return {
        "client_request_id": f"cn-{quantity}",
        "account_id": "paper-cny",
        "market": "CN",
        "symbol": "600000",
        "side": "BUY",
        "order_type": "LIMIT",
        "quantity": quantity,
        "limit_price": "10",
        "previous_close": "10",
    }


def test_preview_and_formal_submit_share_policy_rejection() -> None:
    with TestClient(create_app()) as client:
        preview = client.post("/api/trading/orders/preview", json=cn_order("150"))
        rejected = client.post("/api/trading/orders", json=cn_order("150"))

        assert preview.status_code == 200
        assert preview.json()["accepted"] is False
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "ORDER_POLICY_REJECTED"
        audits = client.get("/api/trading/rejections").json()
        assert audits[0]["checks"][0]["code"] == "CN_BUY_LOT_SIZE"


def test_policy_config_update_versions_and_audits() -> None:
    with TestClient(create_app()) as client:
        before = client.get("/api/trading/config").json()
        updated = client.patch(
            "/api/trading/config/markets/CN",
            json={"slippage_bps": "5", "max_order_notional": "80000"},
        )

        assert before["version"] == 1
        assert updated.status_code == 200
        assert updated.json()["version"] == 2
        assert updated.json()["effective"]["slippage_bps"] == "5"
        assert client.get("/api/trading/config/audit").json()[0]["version"] == 2


def test_rollover_endpoint_is_idempotent() -> None:
    with TestClient(create_app()) as client:
        first = client.post(
            "/api/trading/settlement/rollover",
            json={
                "market": "CN",
                "settlement_date": "2026-07-21",
                "request_id": "rollover-api-1",
            },
        )
        second = client.post(
            "/api/trading/settlement/rollover",
            json={
                "market": "CN",
                "settlement_date": "2026-07-21",
                "request_id": "rollover-api-1",
            },
        )

        assert first.status_code == 200
        assert first.json() == second.json() == []
