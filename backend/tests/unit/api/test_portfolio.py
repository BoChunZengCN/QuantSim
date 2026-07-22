from decimal import Decimal

from fastapi.testclient import TestClient

from quantsim.main import create_app, create_services
from quantsim.trading.models import Market, Position


def test_portfolio_summary_and_positions_are_exposed():
    services = create_services()
    services.trading.repository.positions[("paper-usd", "US", "AAPL")] = Position(
        account_id="paper-usd",
        market=Market.US,
        symbol="AAPL",
        quantity=Decimal("2"),
        average_cost=Decimal("100"),
        latest_price=Decimal("110"),
    )
    client = TestClient(create_app(services=services))

    summary = client.get("/api/portfolio/summary?account_id=paper-usd")
    positions = client.get("/api/portfolio/positions?account_id=paper-usd")

    assert summary.status_code == 200
    assert summary.json()["market_value"] == "220"
    assert positions.status_code == 200
    assert positions.json()[0]["symbol"] == "AAPL"
    assert positions.json()[0]["unrealized_pnl"] == "20"
