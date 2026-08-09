from datetime import UTC, datetime
from decimal import Decimal

from quantsim.market_data.models import QuoteEvent
from quantsim.portfolio.service import PortfolioService
from quantsim.trading.models import Market, Position
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService


def portfolio() -> PortfolioService:
    repository = InMemoryTradingRepository()
    TradingService(repository)
    repository.positions[("paper-usd", "US", "AAPL")] = Position(
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        quantity=Decimal("10"),
        average_cost=Decimal("100"),
        latest_price=Decimal("120"),
        realized_pnl=Decimal("50"),
    )
    account = repository.accounts["paper-usd"]
    repository.accounts["paper-usd"] = account.model_copy(
        update={
            "cash_balance": Decimal("9000"),
            "initial_cash": Decimal("10000"),
        }
    )
    return PortfolioService(repository)


def test_summary_separates_realized_and_unrealized_pnl():
    summary = portfolio().summary("paper-usd")

    assert summary.cash == Decimal("9000")
    assert summary.market_value == Decimal("1200")
    assert summary.total_assets == Decimal("10200")
    assert summary.unrealized_pnl == Decimal("200")
    assert summary.realized_pnl == Decimal("50")
    assert summary.cumulative_pnl == Decimal("200")


def test_daily_snapshot_uses_us_market_local_date():
    service = portfolio()
    instant = datetime(2026, 7, 22, 1, 0, tzinfo=UTC)

    snapshot = service.capture_daily_snapshot("paper-usd", instant)

    assert snapshot.market_date.isoformat() == "2026-07-21"
    assert service.daily_snapshots("paper-usd") == [snapshot]


async def test_daily_pnl_keeps_prior_market_date_baseline_across_same_day_quotes():
    repository = InMemoryTradingRepository()
    trading = TradingService(repository)
    service = PortfolioService(repository)
    repository.positions[("paper-usd", "US", "AAPL")] = Position(
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        quantity=Decimal("10"),
        average_cost=Decimal("100"),
        latest_price=Decimal("120"),
    )
    account = repository.accounts["paper-usd"]
    repository.accounts["paper-usd"] = account.model_copy(
        update={"cash_balance": Decimal("9000"), "initial_cash": Decimal("10000")}
    )
    service.capture_daily_snapshot(
        "paper-usd", datetime(2026, 7, 22, 20, tzinfo=UTC)
    )

    first_quote = QuoteEvent(
        event_id="day-two-quote-1",
        source_id="sim-us",
        market="US",
        symbol="AAPL",
        source_timestamp=datetime(2026, 7, 23, 14, tzinfo=UTC),
        received_timestamp=datetime(2026, 7, 23, 14, tzinfo=UTC),
        sequence=1,
        bid_price=Decimal("124"),
        bid_size=Decimal("10"),
        ask_price=Decimal("126"),
        ask_size=Decimal("10"),
    )
    await trading.process_quote(first_quote)
    service.mark_to_market(first_quote)

    second_quote = first_quote.model_copy(
        update={
            "event_id": "day-two-quote-2",
            "source_timestamp": datetime(2026, 7, 23, 15, tzinfo=UTC),
            "received_timestamp": datetime(2026, 7, 23, 15, tzinfo=UTC),
            "sequence": 2,
            "bid_price": Decimal("129"),
            "ask_price": Decimal("131"),
        }
    )
    await trading.process_quote(second_quote)
    service.mark_to_market(second_quote)

    snapshots = service.daily_snapshots("paper-usd")
    assert len(snapshots) == 2
    assert snapshots[-1].daily_pnl == Decimal("100")
    assert service.summary("paper-usd").daily_pnl == Decimal("100")
