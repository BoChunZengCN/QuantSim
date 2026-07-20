from decimal import Decimal

from quantsim.trading.costs import CostCalculator
from quantsim.trading.models import Market, OrderSide
from quantsim.trading.policy_config import TradingPolicyRegistry


def test_slippage_moves_buy_and_sell_against_trader() -> None:
    calculator = CostCalculator()
    config = TradingPolicyRegistry().effective(Market.CN)

    assert calculator.execution_price(Decimal("10"), OrderSide.BUY, config) == Decimal(
        "10.00"
    )
    assert calculator.execution_price(Decimal("100"), OrderSide.BUY, config) == Decimal(
        "100.02"
    )
    assert calculator.execution_price(Decimal("100"), OrderSide.SELL, config) == Decimal(
        "99.98"
    )


def test_cn_sell_fee_breakdown_includes_tax_and_transfer_fee() -> None:
    calculator = CostCalculator()
    config = TradingPolicyRegistry().effective(Market.CN)

    fees = calculator.fees(
        Market.CN, OrderSide.SELL, Decimal("1000"), Decimal("10"), config
    )

    assert fees.commission == Decimal("5.00")
    assert fees.stamp_duty == Decimal("5.00")
    assert fees.transfer_fee == Decimal("0.10")
    assert fees.total_fee == Decimal("10.10")


def test_cn_buy_has_no_stamp_duty_and_applies_minimum_commission() -> None:
    fees = CostCalculator().fees(
        Market.CN,
        OrderSide.BUY,
        Decimal("100"),
        Decimal("10"),
        TradingPolicyRegistry().effective(Market.CN),
    )

    assert fees.commission == Decimal("5.00")
    assert fees.stamp_duty == Decimal("0")
    assert fees.transfer_fee == Decimal("0.01")
    assert fees.total_fee == Decimal("5.01")


def test_us_commission_is_per_share_with_minimum() -> None:
    calculator = CostCalculator()
    config = TradingPolicyRegistry().effective(Market.US)

    small = calculator.fees(
        Market.US, OrderSide.BUY, Decimal("10"), Decimal("100"), config
    )
    large = calculator.fees(
        Market.US, OrderSide.BUY, Decimal("1000"), Decimal("100"), config
    )

    assert small.commission == Decimal("1.00")
    assert large.commission == Decimal("5.00")
