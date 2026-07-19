from datetime import UTC, datetime
from decimal import Decimal

from quantsim.market_data.models import QuoteEvent
from quantsim.streaming.kafka import decode_event, encode_event
from quantsim.streaming.topics import MARKET_EVENTS_TOPIC


def test_market_event_round_trips_through_versioned_json() -> None:
    timestamp = datetime(2026, 7, 19, tzinfo=UTC)
    event = QuoteEvent(
        event_id="evt-1",
        source_id="sim-1",
        market="US",
        symbol="AAPL",
        source_timestamp=timestamp,
        received_timestamp=timestamp,
        sequence=1,
        bid_price=Decimal("99.99"),
        bid_size=Decimal("10"),
        ask_price=Decimal("100.01"),
        ask_size=Decimal("12"),
    )

    restored = decode_event(encode_event(event))

    assert MARKET_EVENTS_TOPIC == "market.events.v1"
    assert restored == event
