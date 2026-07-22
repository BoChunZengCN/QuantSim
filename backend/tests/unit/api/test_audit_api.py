from fastapi.testclient import TestClient

from quantsim.api.dependencies import build_services
from quantsim.main import create_app
from quantsim.shared.config import Settings


def client_with_order(tmp_path):
    settings = Settings(
        database_path=tmp_path / "audit-api.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)
    client = TestClient(create_app(settings, services=services))
    response = client.post(
        "/api/trading/orders",
        headers={"x-request-id": "trace-audit-api-1"},
        json={
            "client_request_id": "audit-api-order-1",
            "account_id": "paper-usd",
            "market": "US",
            "symbol": "AAPL",
            "side": "BUY",
            "order_type": "LIMIT",
            "quantity": "1",
            "limit_price": "100",
        },
    )
    assert response.status_code == 201
    return client


def test_audit_filters_and_trace_endpoint(tmp_path):
    client = client_with_order(tmp_path)

    events = client.get(
        "/api/audit/events",
        params={
            "account_id": "paper-usd",
            "symbol": "AAPL",
            "result": "SUCCESS",
            "limit": 50,
        },
    )
    trace = client.get("/api/audit/traces/trace-audit-api-1")

    assert events.status_code == 200
    assert len(events.json()["items"]) == 3
    assert all(item["symbol"] == "AAPL" for item in events.json()["items"])
    assert trace.status_code == 200
    assert [item["event_type"] for item in trace.json()] == [
        "ORDER_PREVIEWED",
        "CASH_FROZEN",
        "ORDER_CREATED",
    ]


def test_audit_csv_export_uses_same_filters(tmp_path):
    client = client_with_order(tmp_path)

    response = client.get("/api/exports/audit.csv?account_id=paper-usd&symbol=AAPL")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    lines = response.text.splitlines()
    assert lines[0].startswith("occurred_at,trace_id,sequence,event_type")
    assert any("trace-audit-api-1" in line for line in lines[1:])
