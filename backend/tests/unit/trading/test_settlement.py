from datetime import UTC, date, datetime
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
    assert account.cash_balance == Decimal("98997.80")
    assert account.frozen_cash == Decimal("0")
    assert position.quantity == Decimal("10")
    assert position.average_cost == Decimal("100.02")
    assert [fill.source_id for fill in fills] == ["primary-a", "backup-b"]
    assert sum(fill.total_fee for fill in fills) == Decimal("2.00")
    assert all(fill.config_version == 1 for fill in fills)


@pytest.mark.asyncio
async def test_cn_buy_is_unsettled_until_idempotent_rollover() -> None:
    repository = InMemoryTradingRepository()
    service = TradingService(repository)
    order = await service.submit_order(
        SubmitOrder(
            client_request_id="cn-buy",
            account_id="paper-cny",
            market=Market.CN,
            symbol="600000",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("100"),
            limit_price=Decimal("10"),
        ),
        now=NOW,
    )
    cn_quote = quote("cn-source", 1, "100").model_copy(
        update={"market": "CN", "symbol": "600000", "ask_price": Decimal("10")}
    )
    await service.process_quote(cn_quote)

    position = service.get_position("paper-cny", Market.CN, "600000")
    assert service.get_order(order.order_id).status is OrderStatus.FILLED
    assert position.unsettled_quantity == 100
    assert position.available_quantity == 0

    changed = await service.rollover(
        Market.CN, date(2026, 7, 21), request_id="rollover-1"
    )
    repeated = await service.rollover(
        Market.CN, date(2026, 7, 21), request_id="rollover-1"
    )

    assert changed == repeated
    assert changed[0].available_quantity == 100
