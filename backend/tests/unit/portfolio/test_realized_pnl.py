from datetime import UTC, datetime
from decimal import Decimal

from quantsim.market_data.models import QuoteEvent
from quantsim.portfolio.service import PortfolioService
from quantsim.trading.models import Market, OrderSide, OrderType, SubmitOrder
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def quote(event_id: str, *, bid: str, ask: str, sequence: int) -> QuoteEvent:
    return QuoteEvent(
        event_id=event_id,
        source_id="sim-us",
        market="US",
        symbol="AAPL",
        source_timestamp=NOW,
        received_timestamp=NOW,
        sequence=sequence,
        bid_price=Decimal(bid),
        bid_size=Decimal("100"),
        ask_price=Decimal(ask),
        ask_size=Decimal("100"),
    )


def order(
    request_id: str,
    *,
    side: OrderSide,
    quantity: str,
    limit_price: str,
) -> SubmitOrder:
    return SubmitOrder(
        client_request_id=request_id,
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        side=side,
        order_type=OrderType.LIMIT,
        quantity=Decimal(quantity),
        limit_price=Decimal(limit_price),
    )


async def test_partial_and_full_liquidation_realized_pnl_includes_all_fees() -> None:
    repository = InMemoryTradingRepository()
    trading = TradingService(repository)
    portfolio = PortfolioService(repository)
    trading.update_policy(Market.US, {"slippage_bps": "0"})

    await trading.submit_order(
        order("buy-ten", side=OrderSide.BUY, quantity="10", limit_price="100"),
        now=NOW,
    )
    await trading.process_quote(quote("buy-quote", bid="99", ask="100", sequence=1))

    await trading.submit_order(
        order("sell-four", side=OrderSide.SELL, quantity="4", limit_price="110"),
        now=NOW,
    )
    await trading.process_quote(
        quote("partial-sell-quote", bid="110", ask="111", sequence=2)
    )
    assert portfolio.summary("paper-usd").realized_pnl == Decimal("38.60")

    await trading.submit_order(
        order("sell-six", side=OrderSide.SELL, quantity="6", limit_price="120"),
        now=NOW,
    )
    await trading.process_quote(
        quote("full-sell-quote", bid="120", ask="121", sequence=3)
    )

    assert trading.get_position("paper-usd", Market.US, "AAPL").quantity == 0
    assert portfolio.positions("paper-usd") == []
    assert portfolio.summary("paper-usd").realized_pnl == Decimal("157.00")
