from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from quantsim.trading.models import OrderSide
from quantsim.trading.policies import PolicyCheck, PolicyStatus
from quantsim.trading.policy_config import MarketPolicyConfig


class RiskContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    side: OrderSide
    order_notional: Decimal
    current_symbol_value: Decimal
    current_total_position_value: Decimal
    cash_balance: Decimal
    total_equity: Decimal
    estimated_fees: Decimal
    config: MarketPolicyConfig


def evaluate_risk(context: RiskContext) -> list[PolicyCheck]:
    if context.side is OrderSide.SELL:
        return [_check("risk_sell_exempt", True, "SELL_RISK_EXEMPT", "卖出不增加持仓风险")]
    projected_symbol = context.current_symbol_value + context.order_notional
    projected_total = context.current_total_position_value + context.order_notional
    remaining_cash = (
        context.cash_balance - context.order_notional - context.estimated_fees
    )
    exposure_percent = (
        projected_total / context.total_equity * 100
        if context.total_equity
        else Decimal("100")
    )
    cash_percent = (
        remaining_cash / context.total_equity * 100
        if context.total_equity
        else Decimal("0")
    )
    return [
        _limit_check(
            "order_notional",
            not context.config.order_notional_enabled
            or context.order_notional <= context.config.max_order_notional,
            "ORDER_NOTIONAL_LIMIT",
            context.order_notional,
            context.config.max_order_notional,
        ),
        _limit_check(
            "symbol_position",
            not context.config.symbol_position_enabled
            or projected_symbol <= context.config.max_symbol_position_value,
            "SYMBOL_POSITION_LIMIT",
            projected_symbol,
            context.config.max_symbol_position_value,
        ),
        _limit_check(
            "total_exposure",
            not context.config.total_exposure_enabled
            or exposure_percent <= context.config.max_total_position_percent,
            "TOTAL_EXPOSURE_LIMIT",
            exposure_percent,
            context.config.max_total_position_percent,
        ),
        _minimum_check(
            "cash_buffer",
            not context.config.cash_buffer_enabled
            or cash_percent >= context.config.min_cash_buffer_percent,
            "CASH_BUFFER_LIMIT",
            cash_percent,
            context.config.min_cash_buffer_percent,
        ),
    ]


def _check(rule_id: str, valid: bool, code: str, message: str) -> PolicyCheck:
    return PolicyCheck(
        rule_id=rule_id,
        status=PolicyStatus.PASS if valid else PolicyStatus.FAIL,
        code=f"{code}_OK" if valid and not code.endswith("_EXEMPT") else code,
        message=message,
    )


def _limit_check(
    rule_id: str, valid: bool, code: str, actual: Decimal, limit: Decimal
) -> PolicyCheck:
    return PolicyCheck(
        rule_id=rule_id,
        status=PolicyStatus.PASS if valid else PolicyStatus.FAIL,
        code=f"{code}_OK" if valid else code,
        message="风险阈值检查通过" if valid else "超过风险上限",
        details={"actual": str(actual), "limit": str(limit)},
    )


def _minimum_check(
    rule_id: str, valid: bool, code: str, actual: Decimal, minimum: Decimal
) -> PolicyCheck:
    return PolicyCheck(
        rule_id=rule_id,
        status=PolicyStatus.PASS if valid else PolicyStatus.FAIL,
        code=f"{code}_OK" if valid else code,
        message="现金缓冲检查通过" if valid else "低于最低现金缓冲",
        details={"actual": str(actual), "minimum": str(minimum)},
    )
