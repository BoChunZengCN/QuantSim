from datetime import UTC, datetime
from decimal import Decimal

from quantsim.market_data.models import QuoteEvent
from quantsim.monitoring.quality import EventValidator
from quantsim.storage.memory import InMemoryHistory, InMemoryHotState
from quantsim.streaming.ports import InMemoryEventBus, Pipeline


def valid_quote() -> QuoteEvent:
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


async def test_accepted_event_updates_hot_state_history_and_subscribers() -> None:
    bus = InMemoryEventBus()
    hot = InMemoryHotState()
    history = InMemoryHistory()
    pipeline = Pipeline(bus, hot, history, EventValidator())
    received = []
    bus.subscribe(received.append)

    result = await pipeline.handle(valid_quote())

    assert result.accepted is True
    assert (await hot.latest("US", "AAPL")).event_id == "evt-1"
    assert [event.event_id for event in await history.query("US", "AAPL")] == ["evt-1"]
    assert [event.event_id for event in received] == ["evt-1"]


async def test_rejected_event_does_not_enter_normal_stores() -> None:
    bus = InMemoryEventBus()
    hot = InMemoryHotState()
    history = InMemoryHistory()
    pipeline = Pipeline(bus, hot, history, EventValidator())
    event = valid_quote()

    await pipeline.handle(event)
    result = await pipeline.handle(event)

    assert result.accepted is False
    assert len(await history.query("US", "AAPL")) == 1
