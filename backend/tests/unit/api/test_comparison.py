from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from quantsim.main import create_app, create_services
from quantsim.market_data.models import QuoteEvent


def quote(source_id: str, price: str, sequence: int = 1) -> QuoteEvent:
    now = datetime.now(UTC)
    mid = Decimal(price)
    return QuoteEvent(
        event_id=f"{source_id}-{sequence}",
        source_id=source_id,
        market="US",
        symbol="AAPL",
        source_timestamp=now,
        received_timestamp=now,
        sequence=sequence,
        bid_price=mid - Decimal("0.01"),
        bid_size=Decimal("10"),
        ask_price=mid + Decimal("0.01"),
        ask_size=Decimal("10"),
    )


def test_comparison_api_returns_multi_source_scores() -> None:
    services = create_services()
    with TestClient(create_app(services=services)) as client:
        for source_id, price in [("a", "99"), ("b", "100"), ("c", "101")]:
            services.run(services.pipeline.handle(quote(source_id, price)))

        response = client.get("/api/comparison/US/AAPL")

    assert response.status_code == 200
    assert Decimal(response.json()["benchmark"]["price"]) == Decimal("100")
    assert set(response.json()["scores"]) == {"a", "b", "c"}


def test_benchmark_can_be_set_and_cleared() -> None:
    services = create_services()
    with TestClient(create_app(services=services)) as client:
        response = client.put("/api/comparison/US/AAPL/benchmark", json={"source_id": "a"})
        assert response.status_code == 200
        assert response.json()["source_id"] == "a"

        cleared = client.delete("/api/comparison/US/AAPL/benchmark")
        assert cleared.json()["source_id"] is None
