from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator


class Market(StrEnum):
    US = "US"
    CN = "CN"


class Currency(StrEnum):
    USD = "USD"
    CNY = "CNY"


class OrderSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(StrEnum):
    PENDING = "PENDING"
    OPEN = "OPEN"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class OrderRecoveryStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RECOVERY_PENDING = "RECOVERY_PENDING"


class Order(BaseModel):
    model_config = ConfigDict(frozen=True)

    order_id: str = Field(min_length=1)
    client_request_id: str = Field(min_length=1)
    account_id: str = Field(min_length=1)
    market: Market
    symbol: str = Field(min_length=1)
    side: OrderSide
    order_type: OrderType
    quantity: Decimal = Field(gt=0)
    limit_price: Decimal | None = Field(default=None, gt=0)
    previous_close: Decimal | None = Field(default=None, gt=0)
    filled_quantity: Decimal = Field(default=Decimal("0"), ge=0)
    average_fill_price: Decimal | None = Field(default=None, gt=0)
    status: OrderStatus = OrderStatus.PENDING
    created_at: datetime
    updated_at: datetime
    ended_at: datetime | None = None
    reason: str | None = None
    config_version: int = Field(default=1, ge=1)
    estimated_fees: Decimal = Field(default=Decimal("0"), ge=0)
    reserved_cash: Decimal = Field(default=Decimal("0"), ge=0)
    recovery_status: OrderRecoveryStatus = OrderRecoveryStatus.ACTIVE
    trace_id: str | None = None

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_order(self) -> "Order":
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit_price is required for LIMIT orders")
        if self.order_type is OrderType.MARKET and self.limit_price is not None:
            raise ValueError("limit_price is not allowed for MARKET orders")
        if self.filled_quantity > self.quantity:
            raise ValueError("filled_quantity cannot exceed quantity")
        return self

    @computed_field
    @property
    def remaining_quantity(self) -> Decimal:
        return self.quantity - self.filled_quantity

    def open(self, now: datetime) -> "Order":
        from quantsim.trading.errors import InvalidOrderTransition

        if self.status is not OrderStatus.PENDING:
            raise InvalidOrderTransition(f"cannot open order in {self.status}")
        return self.model_copy(update={"status": OrderStatus.OPEN, "updated_at": now})

    def apply_fill(self, quantity: Decimal, price: Decimal, now: datetime) -> "Order":
        from quantsim.trading.errors import InvalidOrderTransition

        if self.status not in {OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED}:
            raise InvalidOrderTransition(f"cannot fill order in {self.status}")
        if quantity <= 0 or quantity > self.remaining_quantity or price <= 0:
            raise InvalidOrderTransition("invalid fill quantity or price")
        previous_value = (self.average_fill_price or Decimal("0")) * self.filled_quantity
        filled_quantity = self.filled_quantity + quantity
        average = (previous_value + price * quantity) / filled_quantity
        terminal = filled_quantity == self.quantity
        return self.model_copy(
            update={
                "filled_quantity": filled_quantity,
                "average_fill_price": average,
                "status": OrderStatus.FILLED if terminal else OrderStatus.PARTIALLY_FILLED,
                "updated_at": now,
                "ended_at": now if terminal else None,
            }
        )

    def cancel(self, now: datetime) -> "Order":
        from quantsim.trading.errors import InvalidOrderTransition

        if self.status not in {OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED}:
            raise InvalidOrderTransition(f"cannot cancel order in {self.status}")
        return self.model_copy(
            update={"status": OrderStatus.CANCELLED, "updated_at": now, "ended_at": now}
        )


class Account(BaseModel):
    model_config = ConfigDict(frozen=True)

    account_id: str
    name: str
    market: Market
    currency: Currency
    cash_balance: Decimal
    frozen_cash: Decimal = Decimal("0")
    initial_cash: Decimal | None = None

    @computed_field
    @property
    def available_cash(self) -> Decimal:
        return self.cash_balance - self.frozen_cash


class Fill(BaseModel):
    model_config = ConfigDict(frozen=True)

    fill_id: str
    order_id: str
    account_id: str
    market: Market
    symbol: str
    side: OrderSide
    quantity: Decimal
    price: Decimal
    raw_price: Decimal
    slippage_bps: Decimal = Decimal("0")
    commission: Decimal = Decimal("0")
    stamp_duty: Decimal = Decimal("0")
    transfer_fee: Decimal = Decimal("0")
    total_fee: Decimal = Decimal("0")
    config_version: int = 1
    source_id: str
    source_timestamp: datetime
    received_timestamp: datetime
    created_at: datetime


class Position(BaseModel):
    model_config = ConfigDict(frozen=True)

    account_id: str
    market: Market
    symbol: str
    quantity: Decimal = Decimal("0")
    frozen_quantity: Decimal = Decimal("0")
    unsettled_quantity: Decimal = Decimal("0")
    average_cost: Decimal = Decimal("0")
    latest_price: Decimal | None = None
    realized_pnl: Decimal = Decimal("0")
    last_settlement_date: date | None = None

    @computed_field
    @property
    def available_quantity(self) -> Decimal:
        return self.quantity - self.frozen_quantity - self.unsettled_quantity

    @computed_field
    @property
    def settled_quantity(self) -> Decimal:
        return self.quantity - self.unsettled_quantity

    @computed_field
    @property
    def unrealized_pnl(self) -> Decimal:
        if self.latest_price is None:
            return Decimal("0")
        return (self.latest_price - self.average_cost) * self.quantity


class LedgerEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    entry_id: str
    account_id: str
    amount: Decimal
    kind: str
    reference_id: str
    created_at: datetime


class TradingEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_type: str
    occurred_at: datetime
    data: dict[str, object]


class SubmitOrder(BaseModel):
    model_config = ConfigDict(frozen=True)

    client_request_id: str = Field(min_length=1)
    account_id: str = Field(min_length=1)
    market: Market
    symbol: str = Field(min_length=1)
    side: OrderSide
    order_type: OrderType
    quantity: Decimal = Field(gt=0)
    limit_price: Decimal | None = Field(default=None, gt=0)
    previous_close: Decimal | None = Field(default=None, gt=0)

    @field_validator("symbol")
    @classmethod
    def normalize_submit_symbol(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_submit_order(self) -> "SubmitOrder":
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit_price is required for LIMIT orders")
        if self.order_type is OrderType.MARKET and self.limit_price is not None:
            raise ValueError("limit_price is not allowed for MARKET orders")
        return self
