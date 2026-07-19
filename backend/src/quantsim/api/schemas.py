from decimal import Decimal

from pydantic import BaseModel, Field


class SourceCreate(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    market: str = "US"
    initial_price: Decimal = Field(default=Decimal("100.00"), gt=0)
    events_per_second: int = Field(default=2, ge=1, le=1000)
    volatility: Decimal = Field(default=Decimal("0.001"), ge=0, le=Decimal("0.25"))
    seed: int = 1


class SubscriptionCreate(BaseModel):
    symbol: str = Field(min_length=1)


class InjectionCreate(BaseModel):
    type: str = Field(pattern="^(duplicate|out_of_order|delay)$")


class SourceSelection(BaseModel):
    source_id: str = Field(min_length=1)
    confirm_unhealthy: bool = False


class BenchmarkSelection(BaseModel):
    source_id: str = Field(min_length=1)


class AutoSwitchUpdate(BaseModel):
    enabled: bool
