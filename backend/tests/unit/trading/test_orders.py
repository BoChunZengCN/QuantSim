from datetime import UTC, datetime
from decimal import Decimal

import pytest

from quantsim.trading.errors import (
    AccountMarketMismatch,
    DuplicateRequest,
    InsufficientCash,
)
from quantsim.trading.models import (
    Market,
    OrderSide,
    OrderStatus,
    OrderType,
    SubmitOrder,
)
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def service() -> TradingService:
    return TradingService(InMemoryTradingRepository())


def limit_buy(
    *,
    account_id: str = "paper-usd",
    market: Market = Market.US,
    quantity: str = "10",
    price: str = "100",
    request_id: str = "request-1",
) -> SubmitOrder:
    return SubmitOrder(
        client_request_id=request_id,
        account_id=account_id,
        market=market,
        symbol="AAPL" if market is Market.US else "600000",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal(quantity),
        limit_price=Decimal(price),
    )


@pytest.mark.asyncio
async def test_limit_buy_freezes_cash_and_cancel_releases_it() -> None:
    trading = service()

    order = await trading.submit_order(limit_buy(), now=NOW)

    assert order.status is OrderStatus.OPEN
    assert trading.get_account("paper-usd").frozen_cash == Decimal("1000")

    cancelled = await trading.cancel_order(order.order_id, now=NOW)

    assert cancelled.status is OrderStatus.CANCELLED
    assert trading.get_account("paper-usd").frozen_cash == Decimal("0")


@pytest.mark.asyncio
async def test_cn_order_rejects_usd_account_without_mutation() -> None:
    trading = service()

    with pytest.raises(AccountMarketMismatch):
        await trading.submit_order(limit_buy(market=Market.CN), now=NOW)

    assert trading.list_orders() == []
    assert trading.get_account("paper-usd").frozen_cash == Decimal("0")


@pytest.mark.asyncio
async def test_insufficient_cash_rejects_order() -> None:
    with pytest.raises(InsufficientCash):
        await service().submit_order(limit_buy(quantity="2000", price="100"), now=NOW)


@pytest.mark.asyncio
async def test_client_request_id_is_idempotent() -> None:
    trading = service()
    await trading.submit_order(limit_buy(), now=NOW)

    with pytest.raises(DuplicateRequest):
        await trading.submit_order(limit_buy(), now=NOW)
