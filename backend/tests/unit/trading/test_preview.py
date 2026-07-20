from datetime import UTC, datetime
from decimal import Decimal

import pytest

from quantsim.trading.errors import OrderPolicyRejected
from quantsim.trading.models import Market, OrderSide, OrderType, SubmitOrder
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService

NOW = datetime(2026, 7, 20, 10, tzinfo=UTC)


def cn_buy(quantity: str = "100", price: str = "10") -> SubmitOrder:
    return SubmitOrder(
        client_request_id=f"cn-{quantity}-{price}",
        account_id="paper-cny",
        market=Market.CN,
        symbol="600000",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal(quantity),
        limit_price=Decimal(price),
        previous_close=Decimal("10"),
    )


def test_preview_is_read_only_and_estimates_cn_costs() -> None:
    service = TradingService(InMemoryTradingRepository())
    before = service.get_account("paper-cny")

    preview = service.preview_order(cn_buy())

    assert preview.accepted
    assert preview.estimated_price == Decimal("10.00")
    assert preview.estimated_fees.total_fee == Decimal("5.01")
    assert preview.estimated_frozen_cash == Decimal("1005.01")
    assert service.get_account("paper-cny") == before
    assert service.list_orders() == []


@pytest.mark.asyncio
async def test_preview_and_submit_reject_same_cn_lot_without_side_effects() -> None:
    service = TradingService(InMemoryTradingRepository())
    command = cn_buy(quantity="150")
    before = service.get_account("paper-cny")

    preview = service.preview_order(command)
    with pytest.raises(OrderPolicyRejected) as caught:
        await service.submit_order(command, now=NOW)

    assert not preview.accepted
    assert [item.code for item in caught.value.checks] == [
        item.code for item in preview.failed_checks
    ]
    assert service.get_account("paper-cny") == before
    assert service.list_orders() == []
    assert service.list_rejections()[0].client_request_id == command.client_request_id
