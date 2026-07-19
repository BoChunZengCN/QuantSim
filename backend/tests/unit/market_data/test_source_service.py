import pytest
from asyncio import Event, wait_for

from quantsim.market_data.models import MarketEvent
from quantsim.market_data.service import InvalidSourceTransition, SourceService, SourceState
from quantsim.market_data.simulator import SourceConfig


async def test_source_lifecycle_and_subscriptions() -> None:
    service = SourceService()
    source = await service.create(SourceConfig(id="sim-1", name="Simulator"))

    assert source.state is SourceState.CREATED
    await service.add_subscription("sim-1", "aapl")
    assert (await service.get("sim-1")).symbols == ("AAPL",)

    await service.start("sim-1")
    assert (await service.get("sim-1")).state is SourceState.RUNNING
    await service.pause("sim-1")
    assert (await service.get("sim-1")).state is SourceState.PAUSED
    await service.resume("sim-1")
    assert (await service.get("sim-1")).state is SourceState.RUNNING
    await service.stop("sim-1")
    assert (await service.get("sim-1")).state is SourceState.STOPPED


async def test_stopped_source_cannot_restart() -> None:
    service = SourceService()
    await service.create(SourceConfig(id="sim-1", name="Simulator"))
    await service.stop("sim-1")

    with pytest.raises(InvalidSourceTransition):
        await service.start("sim-1")


async def test_running_source_emits_events_to_handler() -> None:
    received: list[MarketEvent] = []
    emitted = Event()

    async def handle(event: MarketEvent) -> None:
        received.append(event)
        emitted.set()

    service = SourceService(event_handler=handle)
    await service.create(
        SourceConfig(id="sim-1", name="Simulator", symbols=["AAPL"], events_per_second=1000)
    )

    await service.start("sim-1")
    await wait_for(emitted.wait(), timeout=1)
    await service.stop("sim-1")

    assert received[0].symbol == "AAPL"


async def test_duplicate_injection_replays_next_event_once() -> None:
    received: list[MarketEvent] = []
    duplicated = Event()

    async def handle(event: MarketEvent) -> None:
        received.append(event)
        if len(received) >= 2:
            duplicated.set()

    service = SourceService(event_handler=handle)
    await service.create(
        SourceConfig(id="sim-1", name="Simulator", symbols=["AAPL"], events_per_second=1000)
    )
    await service.inject("sim-1", "duplicate")
    await service.start("sim-1")
    await wait_for(duplicated.wait(), timeout=1)
    await service.stop("sim-1")

    assert received[0].event_id == received[1].event_id
