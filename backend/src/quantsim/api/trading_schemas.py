from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from quantsim.trading.models import Currency, Market


class TradingAccountCreate(BaseModel):
    account_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    market: Market
    currency: Currency
    initial_cash: Decimal = Field(gt=0)


class SettlementRollover(BaseModel):
    market: Market
    settlement_date: date
    request_id: str = Field(min_length=1)


class OrderRecoveryResume(BaseModel):
    order_ids: list[str] = Field(min_length=1, max_length=100)
