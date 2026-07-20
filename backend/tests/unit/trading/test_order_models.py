from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantsim.trading.errors import InvalidOrderTransition
from quantsim.trading.models import (
    Market,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
)

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def limit_buy(*, quantity: str = "10", limit_price: str = "100") -> Order:
    return Order(
        order_id="order-1",
        client_request_id="request-1",
        account_id="paper-usd",
        market=Market.US,
        symbol="aapl",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal(quantity),
        limit_price=Decimal(limit_price),
        created_at=NOW,
        updated_at=NOW,
    )


def test_order_moves_from_pending_through_partial_to_filled() -> None:
    opened = limit_buy().open(NOW)
    partial = opened.apply_fill(Decimal("4"), Decimal("99"), NOW)
    filled = partial.apply_fill(Decimal("6"), Decimal("98"), NOW)

    assert opened.status is OrderStatus.OPEN
    assert partial.status is OrderStatus.PARTIALLY_FILLED
    assert partial.remaining_quantity == Decimal("6")
    assert filled.status is OrderStatus.FILLED
    assert filled.remaining_quantity == Decimal("0")
    assert filled.average_fill_price == Decimal("98.4")


def test_terminal_order_cannot_be_cancelled() -> None:
    filled = limit_buy().open(NOW).apply_fill(Decimal("10"), Decimal("100"), NOW)

    with pytest.raises(InvalidOrderTransition):
        filled.cancel(NOW)


def test_limit_order_requires_price_and_normalizes_symbol() -> None:
    with pytest.raises(ValidationError):
        limit_buy(limit_price="0")

    assert limit_buy().symbol == "AAPL"


def test_fill_cannot_exceed_remaining_quantity() -> None:
    with pytest.raises(InvalidOrderTransition):
        limit_buy().open(NOW).apply_fill(Decimal("11"), Decimal("100"), NOW)
