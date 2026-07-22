from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from quantsim.api.dependencies import build_services
from quantsim.main import create_app
from quantsim.market_data.models import QuoteEvent
from quantsim.persistence.database import Database
from quantsim.persistence.repository import SqliteTradingRepository
from quantsim.trading.models import Market, OrderSide, OrderStatus, OrderType, SubmitOrder
from quantsim.trading.service import TradingService
from quantsim.shared.config import Settings

NOW = datetime(2026, 7, 22, 10, tzinfo=UTC)


def service(tmp_path) -> TradingService:
    return TradingService(
        SqliteTradingRepository(
            Database(tmp_path / "recovery.db", tmp_path / "backups")
        )
    )


def quote() -> QuoteEvent:
    return QuoteEvent(
        event_id="quote-recovery-1",
        source_id="sim-us",
        market="US",
        symbol="AAPL",
        source_timestamp=NOW,
        received_timestamp=NOW,
        sequence=1,
        bid_price=Decimal("98"),
        bid_size=Decimal("100"),
        ask_price=Decimal("99"),
        ask_size=Decimal("100"),
    )


@pytest.mark.asyncio
async def test_recovered_order_waits_for_manual_resume(tmp_path):
    first = service(tmp_path)
    order = await first.submit_order(
        SubmitOrder(
            client_request_id="recovery-order-1",
            account_id="paper-usd",
            market=Market.US,
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            limit_price=Decimal("100"),
        ),
        now=NOW,
    )
    restarted = service(tmp_path)

    assert await restarted.process_quote(quote()) == []
    assert restarted.get_order(order.order_id).status is OrderStatus.OPEN

    resumed = await restarted.resume_recovered_orders(
        [order.order_id], trace_id="resume-trace-1", now=NOW
    )
    fills = await restarted.process_quote(quote())

    assert resumed[0].order_id == order.order_id
    assert len(fills) == 1
    assert restarted.get_order(order.order_id).status is OrderStatus.FILLED


@pytest.mark.asyncio
async def test_recovery_endpoint_resumes_selected_order(tmp_path):
    settings = Settings(
        database_path=tmp_path / "api-recovery.db",
        backup_dir=tmp_path / "backups",
    )
    first = build_services(settings, persistent=True)
    order = await first.trading.submit_order(
        SubmitOrder(
            client_request_id="api-recovery-order-1",
            account_id="paper-usd",
            market=Market.US,
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            limit_price=Decimal("100"),
        ),
        now=NOW,
    )
    restarted = build_services(settings, persistent=True)
    client = TestClient(create_app(settings, services=restarted))

    response = client.post(
        "/api/trading/orders/recovery/resume",
        headers={"x-request-id": "resume-api-trace"},
        json={"order_ids": [order.order_id]},
    )

    assert response.status_code == 200
    assert response.json()[0]["recovery_status"] == "ACTIVE"
    assert restarted.trading.repository.get_trace("resume-api-trace")[0].event_type == (
        "ORDER_RECOVERY_RESUMED"
    )
