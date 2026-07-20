from decimal import Decimal

from quantsim.trading.models import Market, OrderSide
from quantsim.trading.policy_config import TradingPolicyRegistry
from quantsim.trading.risk import RiskContext, evaluate_risk


def test_risk_reports_all_enabled_buy_limit_failures() -> None:
    config = TradingPolicyRegistry().effective(Market.US).model_copy(
        update={
            "max_order_notional": Decimal("100"),
            "max_symbol_position_value": Decimal("100"),
            "max_total_position_percent": Decimal("20"),
            "min_cash_buffer_percent": Decimal("50"),
        }
    )
    checks = evaluate_risk(
        RiskContext(
            side=OrderSide.BUY,
            order_notional=Decimal("200"),
            current_symbol_value=Decimal("0"),
            current_total_position_value=Decimal("0"),
            cash_balance=Decimal("250"),
            total_equity=Decimal("250"),
            estimated_fees=Decimal("1"),
            config=config,
        )
    )

    assert {item.code for item in checks if item.status == "FAIL"} == {
        "ORDER_NOTIONAL_LIMIT",
        "SYMBOL_POSITION_LIMIT",
        "TOTAL_EXPOSURE_LIMIT",
        "CASH_BUFFER_LIMIT",
    }


def test_disabled_limits_and_sell_orders_do_not_block() -> None:
    config = TradingPolicyRegistry().effective(Market.US).model_copy(
        update={
            "order_notional_enabled": False,
            "symbol_position_enabled": False,
            "total_exposure_enabled": False,
            "cash_buffer_enabled": False,
        }
    )
    checks = evaluate_risk(
        RiskContext(
            side=OrderSide.SELL,
            order_notional=Decimal("999999"),
            current_symbol_value=Decimal("999999"),
            current_total_position_value=Decimal("999999"),
            cash_balance=Decimal("0"),
            total_equity=Decimal("1"),
            estimated_fees=Decimal("1"),
            config=config,
        )
    )

    assert all(item.status != "FAIL" for item in checks)
