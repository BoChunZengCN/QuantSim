from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantsim.market_data.models import QuoteEvent, TradeEvent


def quote_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "event_id": "evt-1",
        "source_id": "sim-1",
        "market": "US",
        "symbol": "aapl",
        "source_timestamp": datetime(2026, 7, 19, tzinfo=UTC),
        "received_timestamp": datetime(2026, 7, 19, tzinfo=UTC),
        "sequence": 1,
        "bid_price": Decimal("199.10"),
        "bid_size": Decimal("10"),
        "ask_price": Decimal("199.20"),
        "ask_size": Decimal("12"),
    }
    payload.update(overrides)
    return payload


def test_quote_normalizes_symbol_and_applies_schema_defaults() -> None:
    event = QuoteEvent(**quote_payload())

    assert event.event_type == "quote"
    assert event.schema_version == 1
    assert event.symbol == "AAPL"


def test_quote_serializes_decimal_values_as_strings() -> None:
    event = QuoteEvent(**quote_payload())

    payload = event.model_dump(mode="json")

    assert payload["bid_price"] == "199.10"
    assert payload["ask_size"] == "12"


def test_quote_rejects_crossed_book() -> None:
    with pytest.raises(ValidationError, match="bid_price"):
        QuoteEvent(**quote_payload(bid_price=Decimal("200"), ask_price=Decimal("199")))


def test_quote_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        QuoteEvent(**quote_payload(source_timestamp=datetime(2026, 7, 19)))


def test_trade_requires_positive_price_and_quantity() -> None:
    with pytest.raises(ValidationError):
        TradeEvent(
            event_id="trade-1",
            source_id="sim-1",
            market="US",
            symbol="AAPL",
            source_timestamp=datetime.now(UTC),
            received_timestamp=datetime.now(UTC),
            sequence=2,
            price=Decimal("0"),
            quantity=Decimal("1"),
        )
