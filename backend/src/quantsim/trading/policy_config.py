from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from quantsim.trading.models import Market


class MarketPolicyConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    commission_rate: Decimal = Field(default=Decimal("0"), ge=0)
    commission_per_share: Decimal = Field(default=Decimal("0"), ge=0)
    minimum_commission: Decimal = Field(default=Decimal("0"), ge=0)
    stamp_duty_rate: Decimal = Field(default=Decimal("0"), ge=0)
    transfer_fee_rate: Decimal = Field(default=Decimal("0"), ge=0)
    slippage_bps: Decimal = Field(default=Decimal("2"), ge=0)
    max_order_notional: Decimal = Field(gt=0)
    max_symbol_position_value: Decimal = Field(gt=0)
    max_total_position_percent: Decimal = Field(ge=0, le=100)
    min_cash_buffer_percent: Decimal = Field(ge=0, le=100)
    order_notional_enabled: bool = True
    symbol_position_enabled: bool = True
    total_exposure_enabled: bool = True
    cash_buffer_enabled: bool = True
    buy_lot_size: Decimal = Field(default=Decimal("0"), ge=0)
    price_limit_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    t_plus_one: bool = False

    @model_validator(mode="after")
    def validate_portfolio_limits(self) -> "MarketPolicyConfig":
        if self.max_total_position_percent + self.min_cash_buffer_percent > 100:
            raise ValueError(
                "max_total_position_percent and min_cash_buffer_percent cannot exceed 100"
            )
        return self


class TradingConfigAudit(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: int
    market: Market
    before: dict[str, object]
    after: dict[str, object]
    actor_id: str = "local-user"
    changed_at: datetime


def _cn_defaults() -> MarketPolicyConfig:
    return MarketPolicyConfig(
        commission_rate=Decimal("0.0003"),
        minimum_commission=Decimal("5"),
        stamp_duty_rate=Decimal("0.0005"),
        transfer_fee_rate=Decimal("0.00001"),
        max_order_notional=Decimal("100000"),
        max_symbol_position_value=Decimal("200000"),
        max_total_position_percent=Decimal("80"),
        min_cash_buffer_percent=Decimal("10"),
        buy_lot_size=Decimal("100"),
        price_limit_percent=Decimal("10"),
        t_plus_one=True,
    )


def _us_defaults() -> MarketPolicyConfig:
    return MarketPolicyConfig(
        commission_per_share=Decimal("0.005"),
        minimum_commission=Decimal("1"),
        max_order_notional=Decimal("50000"),
        max_symbol_position_value=Decimal("100000"),
        max_total_position_percent=Decimal("80"),
        min_cash_buffer_percent=Decimal("10"),
    )


class TradingPolicyRegistry:
    def __init__(self) -> None:
        self.version = 1
        self._markets = {Market.CN: _cn_defaults(), Market.US: _us_defaults()}
        self._snapshots: dict[int, dict[Market, MarketPolicyConfig]] = {
            self.version: deepcopy(self._markets)
        }
        self.audits: list[TradingConfigAudit] = []

    def effective(self, market: Market) -> MarketPolicyConfig:
        return self._markets[market]

    def snapshot(self, version: int, market: Market) -> MarketPolicyConfig:
        return self._snapshots[version][market]

    def snapshots(self) -> dict[int, dict[Market, MarketPolicyConfig]]:
        return deepcopy(self._snapshots)

    def hydrate(
        self,
        snapshots: dict[int, dict[Market, MarketPolicyConfig]],
        *,
        audits: list[TradingConfigAudit] | None = None,
    ) -> None:
        if not snapshots:
            return
        latest = max(snapshots)
        self._snapshots = deepcopy(snapshots)
        self.version = latest
        self._markets = deepcopy(self._snapshots[latest])
        if audits is not None:
            self.audits = list(audits)

    def update_market(
        self, market: Market, changes: dict[str, object]
    ) -> TradingConfigAudit:
        before = self._markets[market]
        candidate = MarketPolicyConfig.model_validate(
            {**before.model_dump(), **changes}
        )
        next_version = self.version + 1
        audit = TradingConfigAudit(
            version=next_version,
            market=market,
            before=before.model_dump(mode="json"),
            after=candidate.model_dump(mode="json"),
            changed_at=datetime.now(UTC),
        )
        self._markets = {**self._markets, market: candidate}
        self.version = next_version
        self._snapshots[self.version] = deepcopy(self._markets)
        self.audits.append(audit)
        return audit
