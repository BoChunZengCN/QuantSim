from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from quantsim.trading.models import Market, OrderSide, Position, SubmitOrder
from quantsim.trading.policy_config import MarketPolicyConfig


class PolicyStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"


class PolicyCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    rule_id: str
    status: PolicyStatus
    code: str
    message: str
    details: dict[str, str] = {}


class OrderPolicyContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    command: SubmitOrder
    position: Position | None = None
    estimated_price: Decimal
    previous_close: Decimal | None = None
    config: MarketPolicyConfig


def evaluate_market_rules(context: OrderPolicyContext) -> list[PolicyCheck]:
    if context.command.market is not Market.CN:
        return []
    return [
        _cn_lot_check(context),
        _cn_t_plus_one_check(context),
        _cn_price_limit_check(context),
    ]


def _cn_lot_check(context: OrderPolicyContext) -> PolicyCheck:
    command = context.command
    lot = context.config.buy_lot_size
    valid = True
    code = "CN_LOT_SIZE_OK"
    if lot:
        if command.side is OrderSide.BUY:
            valid = command.quantity % lot == 0
            code = "CN_BUY_LOT_SIZE" if not valid else code
        else:
            available = (
                context.position.available_quantity if context.position else Decimal("0")
            )
            odd_lot_full_exit = available < lot and command.quantity == available
            valid = command.quantity % lot == 0 or odd_lot_full_exit
            code = "CN_SELL_LOT_SIZE" if not valid else code
    return PolicyCheck(
        rule_id="cn_lot",
        status=PolicyStatus.PASS if valid else PolicyStatus.FAIL,
        code=code,
        message="A股委托数量符合整手规则" if valid else "A股委托数量不符合整手规则",
        details={"lot_size": str(lot)},
    )


def _cn_t_plus_one_check(context: OrderPolicyContext) -> PolicyCheck:
    if context.command.side is OrderSide.BUY or not context.config.t_plus_one:
        return PolicyCheck(
            rule_id="cn_t_plus_one",
            status=PolicyStatus.PASS,
            code="CN_T_PLUS_ONE_OK",
            message="无需检查A股可卖数量",
        )
    available = (
        context.position.available_quantity if context.position else Decimal("0")
    )
    valid = context.command.quantity <= available
    return PolicyCheck(
        rule_id="cn_t_plus_one",
        status=PolicyStatus.PASS if valid else PolicyStatus.FAIL,
        code="CN_T_PLUS_ONE" if not valid else "CN_T_PLUS_ONE_OK",
        message="A股可卖数量充足" if valid else "当日买入持仓尚不可卖",
        details={"available_quantity": str(available)},
    )


def _cn_price_limit_check(context: OrderPolicyContext) -> PolicyCheck:
    if context.previous_close is None:
        return PolicyCheck(
            rule_id="cn_price_limit",
            status=PolicyStatus.SKIP,
            code="SKIPPED_NO_REFERENCE",
            message="缺少前收盘价，跳过涨跌停检查",
        )
    ratio = context.config.price_limit_percent / Decimal("100")
    lower = context.previous_close * (Decimal("1") - ratio)
    upper = context.previous_close * (Decimal("1") + ratio)
    valid = lower <= context.estimated_price <= upper
    return PolicyCheck(
        rule_id="cn_price_limit",
        status=PolicyStatus.PASS if valid else PolicyStatus.FAIL,
        code="CN_PRICE_LIMIT" if not valid else "CN_PRICE_LIMIT_OK",
        message="委托价格位于涨跌停范围内" if valid else "委托价格超出涨跌停范围",
        details={"lower": str(lower), "upper": str(upper)},
    )


def rollover_position(position: Position, settlement_date: date) -> Position:
    return position.model_copy(
        update={
            "unsettled_quantity": Decimal("0"),
            "last_settlement_date": settlement_date,
        }
    )
