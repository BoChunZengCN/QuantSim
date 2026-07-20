from datetime import UTC, datetime
from decimal import Decimal

import pytest

from quantsim.market_data.models import QuoteEvent
from quantsim.trading.coordinator import TradingCoordinator
from quantsim.trading.models import Market, OrderSide, OrderStatus, OrderType, SubmitOrder
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def quote(source_id: str, sequence: int, ask_size: str) -> QuoteEvent:
    return QuoteEvent(
        event_id=f"quote-{sequence}",
        source_id=source_id,
        market="US",
        symbol="AAPL",
        source_timestamp=NOW,
        received_timestamp=NOW,
        sequence=sequence,
        bid_price=Decimal("99"),
        bid_size=Decimal("10"),
        ask_price=Decimal("100"),
        ask_size=Decimal(ask_size),
    )


@pytest.mark.asyncio
async def test_partial_then_full_fill_updates_cash_position_and_source() -> None:
    repository = InMemoryTradingRepository()
    service = TradingService(repository)
    coordinator = TradingCoordinator(service)
    order = await service.submit_order(
        SubmitOrder(
            client_request_id="request-1",
            account_id="paper-usd",
            market=Market.US,
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("10"),
            limit_price=Decimal("101"),
        ),
        now=NOW,
    )

    await coordinator.handle(quote("primary-a", 1, "4"))
    assert service.get_order(order.order_id).status is OrderStatus.PARTIALLY_FILLED

    await coordinator.handle(quote("backup-b", 2, "6"))

    account = service.get_account("paper-usd")
    position = service.get_position("paper-usd", Market.US, "AAPL")
    fills = service.list_fills()
    assert service.get_order(order.order_id).status is OrderStatus.FILLED
    assert account.cash_balance == Decimal("99000")
    assert account.frozen_cash == Decimal("0")
    assert position.quantity == Decimal("10")
    assert position.average_cost == Decimal("100")
    assert [fill.source_id for fill in fills] == ["primary-a", "backup-b"]
