from datetime import UTC, datetime, timedelta
from decimal import Decimal

from quantsim.market_data.models import QuoteEvent
from quantsim.monitoring.models import RejectReason
from quantsim.monitoring.quality import EventValidator


def quote(event_id: str = "evt-1", sequence: int = 1) -> QuoteEvent:
    timestamp = datetime(2026, 7, 19, 10, tzinfo=UTC)
    return QuoteEvent(
        event_id=event_id,
        source_id="sim-1",
        market="US",
        symbol="AAPL",
        source_timestamp=timestamp,
        received_timestamp=timestamp + timedelta(milliseconds=25),
        sequence=sequence,
        bid_price=Decimal("99.99"),
        bid_size=Decimal("10"),
        ask_price=Decimal("100.01"),
        ask_size=Decimal("12"),
    )


def test_validator_accepts_new_event_and_measures_latency() -> None:
    validator = EventValidator(max_latency=timedelta(seconds=1))

    result = validator.validate(quote())

    assert result.accepted is True
    assert validator.snapshot().accepted == 1
    assert validator.snapshot().latency_ms == 25


def test_validator_rejects_duplicate_event_id() -> None:
    validator = EventValidator()
    validator.validate(quote())

    result = validator.validate(quote())

    assert result.reason is RejectReason.DUPLICATE
    assert validator.snapshot().duplicates == 1


def test_validator_rejects_lower_sequence_without_advancing_state() -> None:
    validator = EventValidator()
    validator.validate(quote(event_id="evt-2", sequence=2))

    rejected = validator.validate(quote(event_id="evt-1", sequence=1))
    accepted = validator.validate(quote(event_id="evt-3", sequence=3))

    assert rejected.reason is RejectReason.OUT_OF_ORDER
    assert accepted.accepted is True


def test_validator_rejects_excessive_latency() -> None:
    validator = EventValidator(max_latency=timedelta(milliseconds=100))
    event = quote().model_copy(
        update={"received_timestamp": quote().source_timestamp + timedelta(seconds=2)}
    )

    result = validator.validate(event)

    assert result.reason is RejectReason.INVALID_TIMESTAMP
