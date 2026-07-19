from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

JsonDecimal = Annotated[Decimal, PlainSerializer(str, return_type=str)]
PositiveDecimal = Annotated[JsonDecimal, Field(gt=0)]


class BaseMarketEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_id: str = Field(min_length=1)
    event_type: str
    source_id: str = Field(min_length=1)
    market: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    source_timestamp: datetime
    received_timestamp: datetime
    sequence: int = Field(ge=0)
    schema_version: int = 1

    @field_validator("market", "symbol")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("source_timestamp", "received_timestamp")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include timezone information")
        return value


class QuoteEvent(BaseMarketEvent):
    event_type: Literal["quote"] = "quote"
    bid_price: PositiveDecimal
    bid_size: PositiveDecimal
    ask_price: PositiveDecimal
    ask_size: PositiveDecimal

    @model_validator(mode="after")
    def reject_crossed_book(self) -> "QuoteEvent":
        if self.bid_price > self.ask_price:
            raise ValueError("bid_price must be less than or equal to ask_price")
        return self


class TradeEvent(BaseMarketEvent):
    event_type: Literal["trade"] = "trade"
    price: PositiveDecimal
    quantity: PositiveDecimal


MarketEvent = Annotated[QuoteEvent | TradeEvent, Field(discriminator="event_type")]
