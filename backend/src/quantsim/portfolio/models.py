from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from quantsim.trading.models import Currency, Market


class ValuedPosition(BaseModel):
    model_config = ConfigDict(frozen=True)

    account_id: str
    market: Market
    symbol: str
    quantity: Decimal
    available_quantity: Decimal
    frozen_quantity: Decimal
    unsettled_quantity: Decimal
    average_cost: Decimal
    current_price: Decimal | None
    market_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    return_percent: Decimal


class PortfolioSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    account_id: str
    market: Market
    currency: Currency
    cash: Decimal
    available_cash: Decimal
    frozen_cash: Decimal
    market_value: Decimal
    total_assets: Decimal
    daily_pnl: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    cumulative_fees: Decimal
    cumulative_pnl: Decimal
    cumulative_return_percent: Decimal
    valuation_complete: bool


class DailyAccountSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    account_id: str
    market: Market
    currency: Currency
    market_date: date
    cash: Decimal
    frozen_cash: Decimal
    market_value: Decimal
    total_assets: Decimal
    daily_pnl: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    cumulative_fees: Decimal
    cumulative_pnl: Decimal
    cumulative_return_percent: Decimal
    valuation_complete: bool
    valued_at: datetime
