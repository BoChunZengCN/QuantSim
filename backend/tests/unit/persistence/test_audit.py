from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from quantsim.api.dependencies import build_services
from quantsim.main import create_app
from quantsim.persistence.database import Database
from quantsim.persistence.repository import SqliteTradingRepository
from quantsim.shared.config import Settings
from quantsim.trading.errors import OrderPolicyRejected
from quantsim.trading.models import Currency, Market, OrderSide, OrderType, SubmitOrder
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 22, 10, tzinfo=UTC)


def service(tmp_path) -> TradingService:
    return TradingService(
        SqliteTradingRepository(
            Database(tmp_path / "audit.db", tmp_path / "backups")
        )
    )


@pytest.mark.asyncio
async def test_order_creation_records_one_trace(tmp_path):
    trading = service(tmp_path)
    command = SubmitOrder(
        client_request_id="audit-request-1",
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("2"),
        limit_price=Decimal("100"),
    )

    order = await trading.submit_order(command, now=NOW, trace_id="trace-order-1")
    trace = trading.repository.get_trace("trace-order-1")

    assert order.trace_id == "trace-order-1"
    assert [event.event_type for event in trace] == [
        "ORDER_PREVIEWED",
        "CASH_FROZEN",
        "ORDER_CREATED",
    ]
    assert all(event.order_id == order.order_id for event in trace)


def test_persistence_failure_restores_in_memory_state(tmp_path, monkeypatch):
    trading = service(tmp_path)
    before = list(trading.list_accounts())

    def fail_flush() -> None:
        raise RuntimeError("forced persistence failure")

    monkeypatch.setattr(trading.repository, "flush", fail_flush)

    with pytest.raises(RuntimeError, match="forced persistence failure"):
        trading.create_account(
            account_id="failure-account",
            name="should rollback",
            market=Market.US,
            currency=Currency.USD,
            initial_cash=Decimal("1000"),
        )

    assert trading.list_accounts() == before


@pytest.mark.asyncio
async def test_rejected_order_is_persisted_as_audit_without_order(tmp_path):
    trading = service(tmp_path)
    command = SubmitOrder(
        client_request_id="rejected-request-1",
        account_id="paper-cny",
        market=Market.CN,
        symbol="600000",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("150"),
        limit_price=Decimal("10"),
        previous_close=Decimal("10"),
    )

    with pytest.raises(OrderPolicyRejected):
        await trading.submit_order(command, now=NOW, trace_id="trace-rejected-1")

    restarted = service(tmp_path)
    trace = restarted.repository.get_trace("trace-rejected-1")
    assert [event.event_type for event in trace] == ["ORDER_REJECTED"]
    assert trace[0].result.value == "REJECTED"
    assert restarted.list_orders() == []


def test_http_request_id_becomes_order_trace_id(tmp_path):
    settings = Settings(
        database_path=tmp_path / "api.db",
        backup_dir=tmp_path / "backups",
    )
    services = build_services(settings, persistent=True)
    client = TestClient(create_app(settings, services=services))

    response = client.post(
        "/api/trading/orders",
        headers={"x-request-id": "trace-http-order-1"},
        json={
            "client_request_id": "http-order-1",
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
    assert response.json()["trace_id"] == "trace-http-order-1"
