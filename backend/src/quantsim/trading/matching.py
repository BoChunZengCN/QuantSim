from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from quantsim.market_data.models import QuoteEvent
from quantsim.trading.models import Order, OrderSide, OrderStatus, OrderType


class Match(BaseModel):
    model_config = ConfigDict(frozen=True)

    order_id: str
    quantity: Decimal
    price: Decimal


class MatchingEngine:
    def match(self, quote: QuoteEvent, orders: list[Order]) -> list[Match]:
        buys = [
            order
            for order in orders
            if order.side is OrderSide.BUY
            and order.status in {OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED}
            and (
                order.order_type is OrderType.MARKET
                or (order.limit_price is not None and order.limit_price >= quote.ask_price)
            )
        ]
        sells = [
            order
            for order in orders
            if order.side is OrderSide.SELL
            and order.status in {OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED}
            and (
                order.order_type is OrderType.MARKET
                or (order.limit_price is not None and order.limit_price <= quote.bid_price)
            )
        ]
        buys.sort(
            key=lambda item: (
                -(item.limit_price or Decimal("Infinity")),
                item.created_at,
                item.order_id,
            )
        )
        sells.sort(
            key=lambda item: (
                item.limit_price or Decimal("-Infinity"),
                item.created_at,
                item.order_id,
            )
        )
        matches: list[Match] = []
        self._consume(buys, quote.ask_size, quote.ask_price, matches)
        self._consume(sells, quote.bid_size, quote.bid_price, matches)
        return matches

    @staticmethod
    def _consume(
        orders: list[Order],
        liquidity: Decimal,
        price: Decimal,
        matches: list[Match],
    ) -> None:
        remaining = liquidity
        for order in orders:
            if remaining <= 0:
                break
            quantity = min(order.remaining_quantity, remaining)
            matches.append(Match(order_id=order.order_id, quantity=quantity, price=price))
            remaining -= quantity
