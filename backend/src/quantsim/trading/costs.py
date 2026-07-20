from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, computed_field

from quantsim.trading.models import Market, OrderSide
from quantsim.trading.policy_config import MarketPolicyConfig

MONEY = Decimal("0.01")


class FeeBreakdown(BaseModel):
    model_config = ConfigDict(frozen=True)

    commission: Decimal
    stamp_duty: Decimal
    transfer_fee: Decimal

    @computed_field
    @property
    def total_fee(self) -> Decimal:
        return self.commission + self.stamp_duty + self.transfer_fee


class CostCalculator:
    def execution_price(
        self,
        raw_price: Decimal,
        side: OrderSide,
        config: MarketPolicyConfig,
    ) -> Decimal:
        direction = Decimal("1") if side is OrderSide.BUY else Decimal("-1")
        multiplier = Decimal("1") + direction * config.slippage_bps / Decimal("10000")
        return (raw_price * multiplier).quantize(MONEY, rounding=ROUND_HALF_UP)

    def fees(
        self,
        market: Market,
        side: OrderSide,
        quantity: Decimal,
        price: Decimal,
        config: MarketPolicyConfig,
    ) -> FeeBreakdown:
        notional = quantity * price
        if market is Market.CN:
            commission = max(
                notional * config.commission_rate, config.minimum_commission
            )
            stamp_duty = (
                notional * config.stamp_duty_rate
                if side is OrderSide.SELL
                else Decimal("0")
            )
            transfer_fee = notional * config.transfer_fee_rate
        else:
            commission = max(
                quantity * config.commission_per_share,
                config.minimum_commission,
            )
            stamp_duty = Decimal("0")
            transfer_fee = Decimal("0")
        return FeeBreakdown(
            commission=commission.quantize(MONEY, rounding=ROUND_HALF_UP),
            stamp_duty=stamp_duty.quantize(MONEY, rounding=ROUND_HALF_UP),
            transfer_fee=transfer_fee.quantize(MONEY, rounding=ROUND_HALF_UP),
        )
