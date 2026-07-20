from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from quantsim.main import create_app, create_services
from quantsim.market_data.models import QuoteEvent
from quantsim.trading.models import Market, OrderSide, OrderType, SubmitOrder


def test_websocket_receives_versioned_market_event() -> None:
    services = create_services()
    with TestClient(create_app(services=services)) as client:
        with client.websocket_connect("/ws/events") as websocket:
            now = datetime.now(UTC)
            services.run(
                services.pipeline.handle(
                    QuoteEvent(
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
                )
            )

            message = websocket.receive_json()

    assert message["type"] == "market_event"
    assert message["version"] == 1
    assert message["data"]["event_id"] == "evt-1"


def test_websocket_receives_trading_event() -> None:
    services = create_services()
    with TestClient(create_app(services=services)) as client:
        with client.websocket_connect("/ws/events") as websocket:
            services.run(
                services.trading.submit_order(
                    SubmitOrder(
                        client_request_id="ws-order",
                        account_id="paper-usd",
                        market=Market.US,
                        symbol="AAPL",
                        side=OrderSide.BUY,
                        order_type=OrderType.LIMIT,
                        quantity=Decimal("1"),
                        limit_price=Decimal("100"),
                    )
                )
            )

            message = websocket.receive_json()

    assert message["type"] == "order_updated"
    assert message["version"] == 1
    assert message["data"]["status"] == "OPEN"


def test_websocket_receives_trading_config_event() -> None:
    services = create_services()
    with TestClient(create_app(services=services)) as client:
        with client.websocket_connect("/ws/events") as websocket:
            services.trading.update_policy(Market.CN, {"slippage_bps": "5"})

            message = websocket.receive_json()

    assert message["type"] == "trading_config_updated"
    assert message["version"] == 1
    assert message["data"]["version"] == 2
