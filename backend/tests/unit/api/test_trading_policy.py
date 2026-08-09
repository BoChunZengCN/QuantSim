from fastapi.testclient import TestClient

from quantsim.api.dependencies import build_services
from quantsim.main import create_app
from quantsim.shared.config import Settings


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


def test_policy_config_audit_endpoint_retains_history_after_restart(tmp_path) -> None:
    settings = Settings(
        database_path=tmp_path / "policy-audit-api.db",
        backup_dir=tmp_path / "backups",
    )
    first_services = build_services(settings, persistent=True)
    with TestClient(create_app(settings, services=first_services)) as client:
        updated = client.patch(
            "/api/trading/config/markets/CN",
            json={"slippage_bps": "8", "max_order_notional": "75000"},
        )
        assert updated.status_code == 200
        created = updated.json()["audit"]

    restarted_services = build_services(settings, persistent=True)
    with TestClient(create_app(settings, services=restarted_services)) as client:
        response = client.get("/api/trading/config/audit")

    assert response.status_code == 200
    assert len(response.json()) == 1
    restored = response.json()[0]
    assert restored["version"] == created["version"] == 2
    assert restored["market"] == created["market"] == "CN"
    assert restored["before"] == created["before"]
    assert restored["after"] == created["after"]
    assert restored["actor_id"] == "local-user"
    assert restored["changed_at"] == created["changed_at"]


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
