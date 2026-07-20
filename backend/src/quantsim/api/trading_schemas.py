from decimal import Decimal

from pydantic import BaseModel, Field

from quantsim.trading.models import Currency, Market


class TradingAccountCreate(BaseModel):
    account_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    market: Market
    currency: Currency
    initial_cash: Decimal = Field(gt=0)
