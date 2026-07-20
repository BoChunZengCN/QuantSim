from datetime import date
from decimal import Decimal

from quantsim.trading.models import (
    Market,
    OrderSide,
    OrderType,
    Position,
    SubmitOrder,
)
from quantsim.trading.policies import (
    OrderPolicyContext,
    PolicyStatus,
    evaluate_market_rules,
    rollover_position,
)
from quantsim.trading.policy_config import TradingPolicyRegistry


def command(
    *,
    market: Market = Market.CN,
    side: OrderSide = OrderSide.BUY,
    quantity: str = "100",
    price: str = "10",
) -> SubmitOrder:
    return SubmitOrder(
        client_request_id="request-1",
        account_id="paper-cny" if market is Market.CN else "paper-usd",
        market=market,
        symbol="600000" if market is Market.CN else "AAPL",
        side=side,
        order_type=OrderType.LIMIT,
        quantity=Decimal(quantity),
        limit_price=Decimal(price),
    )


def context(order: SubmitOrder, position: Position | None = None) -> OrderPolicyContext:
    return OrderPolicyContext(
        command=order,
        position=position,
        estimated_price=order.limit_price or Decimal("10"),
        previous_close=Decimal("10"),
        config=TradingPolicyRegistry().effective(order.market),
    )


def test_cn_buy_requires_one_hundred_share_lots() -> None:
    checks = evaluate_market_rules(context(command(quantity="150")))

    assert next(item for item in checks if item.rule_id == "cn_lot").status is PolicyStatus.FAIL
    assert next(item for item in checks if item.rule_id == "cn_lot").code == "CN_BUY_LOT_SIZE"


def test_cn_odd_lot_can_only_be_sold_in_full() -> None:
    position = Position(
        account_id="paper-cny",
        market=Market.CN,
        symbol="600000",
        quantity=Decimal("50"),
        average_cost=Decimal("9"),
    )

    full = evaluate_market_rules(context(command(side=OrderSide.SELL, quantity="50"), position))
    partial = evaluate_market_rules(
        context(command(side=OrderSide.SELL, quantity="20"), position)
    )

    assert all(item.status is not PolicyStatus.FAIL for item in full)
    assert any(item.code == "CN_SELL_LOT_SIZE" for item in partial)


def test_cn_same_day_position_becomes_available_after_rollover() -> None:
    position = Position(
        account_id="paper-cny",
        market=Market.CN,
        symbol="600000",
        quantity=Decimal("100"),
        unsettled_quantity=Decimal("100"),
        average_cost=Decimal("10"),
    )

    checks = evaluate_market_rules(
        context(command(side=OrderSide.SELL), position)
    )
    rolled = rollover_position(position, date(2026, 7, 21))

    assert any(item.code == "CN_T_PLUS_ONE" for item in checks)
    assert rolled.unsettled_quantity == 0
    assert rolled.available_quantity == 100


def test_cn_price_limit_boundary_passes_and_missing_reference_skips() -> None:
    at_limit = context(command(price="11"))
    no_reference = at_limit.model_copy(update={"previous_close": None})

    assert all(
        item.status is not PolicyStatus.FAIL for item in evaluate_market_rules(at_limit)
    )
    price_check = next(
        item for item in evaluate_market_rules(no_reference) if item.rule_id == "cn_price_limit"
    )
    assert price_check.status is PolicyStatus.SKIP
    assert price_check.code == "SKIPPED_NO_REFERENCE"


def test_us_has_no_cn_lot_or_t_plus_one_checks() -> None:
    checks = evaluate_market_rules(
        context(command(market=Market.US, quantity="0.5"))
    )

    assert checks == []
