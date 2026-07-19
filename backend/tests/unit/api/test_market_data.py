from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from quantsim.main import create_app, create_services
from quantsim.market_data.models import QuoteEvent


def quote() -> QuoteEvent:
    now = datetime.now(UTC)
    return QuoteEvent(
        event_id="evt-1",
        source_id="sim-1",
        market="US",
        symbol="AAPL",
        source_timestamp=now,
        received_timestamp=now,
        sequence=1,
        bid_price=Decimal("99.99"),
        bid_size=Decimal("10"),
        ask_price=Decimal("100.01"),
        ask_size=Decimal("12"),
    )


def test_latest_history_and_quality_routes() -> None:
    services = create_services()
    with TestClient(create_app(services=services)) as client:
        services.run(services.pipeline.handle(quote()))

        latest = client.get("/api/market/latest", params={"market": "US", "symbol": "AAPL"})
        history = client.get("/api/market/history", params={"market": "US", "symbol": "AAPL"})
        quality = client.get("/api/quality")

        assert latest.status_code == 200
        assert latest.json()["event_id"] == "evt-1"
        assert [event["event_id"] for event in history.json()] == ["evt-1"]
        assert quality.json()["accepted"] == 1
