from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from quantsim.api.dependencies import build_services
from quantsim.main import create_app
from quantsim.persistence.models import AuditEvent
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


def test_malformed_audit_cursor_returns_stable_422(tmp_path):
    client = client_with_order(tmp_path)

    response = client.get("/api/audit/events", params={"cursor": "not-a-cursor"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_AUDIT_QUERY"


def test_timezone_naive_audit_date_filters_return_stable_422(tmp_path):
    client = client_with_order(tmp_path)

    for parameter in ("start", "end"):
        response = client.get(
            "/api/audit/events",
            params={parameter: "2026-07-22T12:30:00"},
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_AUDIT_QUERY"


def test_audit_csv_export_uses_same_filters(tmp_path):
    client = client_with_order(tmp_path)

    response = client.get("/api/exports/audit.csv?account_id=paper-usd&symbol=AAPL")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    lines = response.text.splitlines()
    assert lines[0].startswith("occurred_at,trace_id,sequence,event_type")
    assert any("trace-audit-api-1" in line for line in lines[1:])


def test_audit_csv_export_streams_more_than_one_page(tmp_path):
    settings = Settings(
        database_path=tmp_path / "large-export.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)
    services.trading.repository.audit_events.extend(
        AuditEvent(
            audit_id=f"audit-export-{index:03d}",
            trace_id=f"trace-export-{index:03d}",
            sequence=1,
            event_type="ORDER_CREATED",
            occurred_at=datetime(2026, 7, 22, tzinfo=UTC)
            + timedelta(seconds=index),
            message=f"event {index}",
        )
        for index in range(501)
    )
    services.trading.repository.flush()
    services.trading.repository.audit_events.clear()
    client = TestClient(create_app(settings, services=services))

    response = client.get("/api/exports/audit.csv?event_type=ORDER_CREATED")

    assert response.status_code == 200
    assert len(response.text.splitlines()) == 502


def test_ledger_csv_export_reads_database_after_memory_history_is_evicted(tmp_path):
    settings = Settings(
        database_path=tmp_path / "ledger-export.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)
    client = TestClient(create_app(settings, services=services))
    created = client.post(
        "/api/trading/orders",
        json={
            "client_request_id": "ledger-export-order",
            "account_id": "paper-usd",
            "market": "US",
            "symbol": "AAPL",
            "side": "BUY",
            "order_type": "LIMIT",
            "quantity": "1",
            "limit_price": "100",
        },
    )
    assert created.status_code == 201
    services.trading.repository.cash_ledger.clear()

    response = client.get("/api/exports/ledger.csv?account_id=paper-usd")

    assert response.status_code == 200
    lines = response.text.splitlines()
    assert len(lines) == 2
    assert "FREEZE" in lines[1]
