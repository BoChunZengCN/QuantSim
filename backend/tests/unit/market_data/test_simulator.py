from decimal import Decimal

from quantsim.market_data.models import QuoteEvent, TradeEvent
from quantsim.market_data.simulator import MockDataSource, SourceConfig


async def collect_events(source: MockDataSource, count: int) -> list[QuoteEvent | TradeEvent]:
    stream = source.events()
    return [await anext(stream) for _ in range(count)]


async def test_same_seed_produces_same_market_values() -> None:
    config = SourceConfig(
        id="sim-1",
        name="US Simulator",
        market="US",
        symbols=["AAPL"],
        initial_price=Decimal("100.00"),
        events_per_second=1000,
        volatility=Decimal("0.002"),
        seed=7,
    )

    left = await collect_events(MockDataSource(config), 4)
    right = await collect_events(MockDataSource(config), 4)

    assert [
        event.model_dump(exclude={"event_id", "source_timestamp", "received_timestamp"})
        for event in left
    ] == [
        event.model_dump(exclude={"event_id", "source_timestamp", "received_timestamp"})
        for event in right
    ]


async def test_simulator_alternates_quote_and_trade_events() -> None:
    source = MockDataSource(SourceConfig(id="sim-1", name="Simulator", symbols=["AAPL"]))

    events = await collect_events(source, 4)

    assert [event.event_type for event in events] == ["quote", "trade", "quote", "trade"]
    assert [event.sequence for event in events] == [1, 2, 3, 4]
