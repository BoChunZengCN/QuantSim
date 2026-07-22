from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from quantsim.market_data.models import QuoteEvent
from quantsim.portfolio.models import (
    DailyAccountSnapshot,
    PortfolioSummary,
    ValuedPosition,
)
from quantsim.trading.models import Market
from quantsim.trading.repository import InMemoryTradingRepository

MARKET_TIMEZONES = {
    Market.US: ZoneInfo("America/New_York"),
    Market.CN: ZoneInfo("Asia/Shanghai"),
}


class PortfolioService:
    def __init__(self, repository: InMemoryTradingRepository) -> None:
        self.repository = repository

    def positions(self, account_id: str) -> list[ValuedPosition]:
        positions = [
            item
            for item in self.repository.positions.values()
            if item.account_id == account_id and item.quantity != 0
        ]
        valued: list[ValuedPosition] = []
        for position in sorted(positions, key=lambda item: item.symbol):
            price = position.latest_price
            market_value = (price or position.average_cost) * position.quantity
            cost_value = position.average_cost * position.quantity
            return_percent = (
                (market_value - cost_value) / cost_value * Decimal("100")
                if cost_value
                else Decimal("0")
            )
            valued.append(
                ValuedPosition(
                    account_id=position.account_id,
                    market=position.market,
                    symbol=position.symbol,
                    quantity=position.quantity,
                    available_quantity=position.available_quantity,
                    frozen_quantity=position.frozen_quantity,
                    unsettled_quantity=position.unsettled_quantity,
                    average_cost=position.average_cost,
                    current_price=price,
                    market_value=market_value,
                    unrealized_pnl=position.unrealized_pnl,
                    realized_pnl=position.realized_pnl,
                    return_percent=return_percent,
                )
            )
        return valued

    def summary(self, account_id: str) -> PortfolioSummary:
        account = self.repository.accounts[account_id]
        positions = self.positions(account_id)
        market_value = sum(
            (item.market_value for item in positions), Decimal("0")
        )
        unrealized = sum(
            (item.unrealized_pnl for item in positions), Decimal("0")
        )
        realized = sum((item.realized_pnl for item in positions), Decimal("0"))
        fees = sum(
            (
                Decimal(str(item.metadata.get("fees", "0")))
                for item in self.repository.cash_ledger
                if item.account_id == account_id
            ),
            Decimal("0"),
        )
        total_assets = account.cash_balance + market_value
        initial_cash = account.initial_cash or account.cash_balance
        cumulative_pnl = total_assets - initial_cash
        snapshots = self.daily_snapshots(account_id)
        daily_pnl = (
            total_assets - snapshots[-1].total_assets if snapshots else Decimal("0")
        )
        return PortfolioSummary(
            account_id=account.account_id,
            market=account.market,
            currency=account.currency,
            cash=account.cash_balance,
            available_cash=account.available_cash,
            frozen_cash=account.frozen_cash,
            market_value=market_value,
            total_assets=total_assets,
            daily_pnl=daily_pnl,
            unrealized_pnl=unrealized,
            realized_pnl=realized,
            cumulative_fees=fees,
            cumulative_pnl=cumulative_pnl,
            cumulative_return_percent=(
                cumulative_pnl / initial_cash * Decimal("100")
                if initial_cash
                else Decimal("0")
            ),
            valuation_complete=all(item.current_price is not None for item in positions),
        )

    def capture_daily_snapshot(
        self, account_id: str, valued_at: datetime
    ) -> DailyAccountSnapshot:
        summary = self.summary(account_id)
        market_date = valued_at.astimezone(MARKET_TIMEZONES[summary.market]).date()
        previous = [
            item
            for item in self.daily_snapshots(account_id)
            if item.market_date < market_date
        ]
        daily_pnl = (
            summary.total_assets - previous[-1].total_assets
            if previous
            else Decimal("0")
        )
        snapshot = DailyAccountSnapshot(
            **summary.model_dump(exclude={"daily_pnl"}),
            market_date=market_date,
            daily_pnl=daily_pnl,
            valued_at=valued_at,
        )
        self.repository.save_daily_snapshot(snapshot)
        return snapshot

    def mark_to_market(self, quote: QuoteEvent) -> list[DailyAccountSnapshot]:
        snapshots: list[DailyAccountSnapshot] = []
        for account in self.repository.accounts.values():
            if account.market.value == quote.market:
                snapshots.append(
                    self.capture_daily_snapshot(
                        account.account_id, quote.received_timestamp
                    )
                )
        return snapshots

    def daily_snapshots(
        self, account_id: str
    ) -> list[DailyAccountSnapshot]:
        return sorted(
            (
                item
                for item in self.repository.daily_snapshots.values()
                if item.account_id == account_id
            ),
            key=lambda item: item.market_date,
        )
