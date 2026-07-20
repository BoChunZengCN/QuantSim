from datetime import UTC, datetime, timedelta
from decimal import Decimal

from quantsim.market_data.models import QuoteEvent
from quantsim.trading.matching import MatchingEngine
from quantsim.trading.models import Market, Order, OrderSide, OrderType

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def order(order_id: str, price: str, created_at: datetime, quantity: str = "4") -> Order:
    return Order(
        order_id=order_id,
        client_request_id=f"request-{order_id}",
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal(quantity),
        limit_price=Decimal(price),
        created_at=created_at,
        updated_at=created_at,
    ).open(created_at)


def quote(*, ask: str = "100", ask_size: str = "6") -> QuoteEvent:
    return QuoteEvent(
        event_id="quote-1",
        source_id="primary",
        market="US",
        symbol="AAPL",
        source_timestamp=NOW,
        received_timestamp=NOW,
        sequence=1,
        bid_price=Decimal("99"),
        bid_size=Decimal("10"),
        ask_price=Decimal(ask),
        ask_size=Decimal(ask_size),
    )


def test_limit_orders_use_price_time_priority_and_share_liquidity() -> None:
    matches = MatchingEngine().match(
        quote(),
        [
            order("at-market-late", "100", NOW + timedelta(seconds=1)),
            order("better-price", "101", NOW),
            order("at-market-early", "100", NOW),
        ],
    )

    assert [(item.order_id, item.quantity, item.price) for item in matches] == [
        ("better-price", Decimal("4"), Decimal("100")),
        ("at-market-early", Decimal("2"), Decimal("100")),
    ]


def test_non_marketable_limit_order_does_not_fill() -> None:
    assert MatchingEngine().match(quote(), [order("low", "99", NOW)]) == []
