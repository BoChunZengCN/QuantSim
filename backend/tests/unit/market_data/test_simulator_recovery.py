import asyncio
from decimal import Decimal

from quantsim.market_data.models import QuoteEvent, TradeEvent
from quantsim.market_data.service import SourceState
from quantsim.market_data.simulator import MockDataSource, SourceConfig
from quantsim.persistence.database import Database
from quantsim.persistence.repository import SqliteTradingRepository
from quantsim.api.dependencies import build_services
from quantsim.shared.config import Settings
from quantsim.trading.models import (
    Market,
    OrderSide,
    OrderStatus,
    OrderType,
    SubmitOrder,
)


async def take(
    source: MockDataSource, count: int
) -> list[QuoteEvent | TradeEvent]:
    stream = source.events()
    return [await anext(stream) for _ in range(count)]


async def test_simulator_continues_deterministically_from_exported_state():
    config = SourceConfig(
        id="persistent-sim",
        name="Persistent Simulator",
        market="US",
        symbols=["AAPL"],
        events_per_second=1000,
        volatility=Decimal("0.002"),
        seed=17,
    )
    uninterrupted = MockDataSource(config)
    await take(uninterrupted, 3)
    state = uninterrupted.export_state(source_status="paused")
    expected = await take(uninterrupted, 2)

    restored = MockDataSource(config)
    restored.restore_state(state)
    actual = await take(restored, 2)

    excluded = {"source_timestamp", "received_timestamp"}
    assert [item.model_dump(exclude=excluded) for item in actual] == [
        item.model_dump(exclude=excluded) for item in expected
    ]


async def test_simulator_state_survives_repository_restart(tmp_path):
    source = MockDataSource(
        SourceConfig(
            id="saved-sim",
            name="Saved Simulator",
            symbols=["AAPL"],
            events_per_second=1000,
        )
    )
    await take(source, 2)
    state = source.export_state(source_status="paused")
    database = Database(tmp_path / "simulator.db", tmp_path / "backups")
    repository = SqliteTradingRepository(database)

    repository.save_simulator_state(state)
    restarted = SqliteTradingRepository(database)

    assert restarted.list_simulator_states() == [state]


async def test_application_restores_running_paused_and_stopped_stopped(tmp_path):
    settings = Settings(
        database_path=tmp_path / "application.db",
        backup_dir=tmp_path / "backups",
    )
    repository = SqliteTradingRepository(
        Database(settings.database_path, settings.backup_dir)
    )
    running_source = MockDataSource(
        SourceConfig(
            id="restored-running-source",
            name="Restored Running Source",
            market="US",
            symbols=["AAPL"],
            events_per_second=1000,
        )
    )
    stopped_source = MockDataSource(
        SourceConfig(
            id="restored-stopped-source",
            name="Restored Stopped Source",
            market="US",
            symbols=["MSFT"],
            events_per_second=1000,
        )
    )
    await take(running_source, 1)
    await take(stopped_source, 1)
    repository.save_simulator_state(
        running_source.export_state(source_status="running")
    )
    repository.save_simulator_state(
        stopped_source.export_state(source_status="stopped")
    )

    services = build_services(settings, persistent=True)
    snapshots = {
        snapshot.id: snapshot
        for snapshot in await services.sources.list()
    }

    assert snapshots["restored-running-source"].state is SourceState.PAUSED
    assert snapshots["restored-running-source"].symbols == ("AAPL",)
    assert snapshots["restored-stopped-source"].state is SourceState.STOPPED
    assert snapshots["restored-stopped-source"].symbols == ("MSFT",)


async def test_restarted_application_routes_next_resumed_quote_to_trading(tmp_path):
    settings = Settings(
        database_path=tmp_path / "application-routing.db",
        backup_dir=tmp_path / "backups",
    )
    first = build_services(settings, persistent=True)
    source = MockDataSource(
        SourceConfig(
            id="restored-source",
            name="Restored Source",
            market="US",
            symbols=["AAPL"],
            events_per_second=1000,
            seed=17,
        )
    )
    await take(source, 2)
    first.trading.repository.save_simulator_state(
        source.export_state(source_status="running")
    )
    await first.routing.assign("US", "AAPL", "restored-source")
    order = await first.trading.submit_order(
        SubmitOrder(
            client_request_id="restored-source-order",
            account_id="paper-usd",
            market=Market.US,
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            limit_price=Decimal("200"),
        )
    )

    restarted = build_services(settings, persistent=True)
    assert (
        restarted.routing.get("US", "AAPL").primary_source_id
        == "restored-source"
    )
    await restarted.trading.resume_recovered_orders(
        [order.order_id],
        trace_id="resume-source-order",
    )
    fill_seen = asyncio.Event()
    restarted.trading_events.subscribe(
        lambda event_type, _: fill_seen.set()
        if event_type == "fill_created"
        else None
    )

    await restarted.sources.resume("restored-source")
    try:
        await asyncio.wait_for(fill_seen.wait(), timeout=1)
    finally:
        await restarted.sources.stop("restored-source")

    assert restarted.trading.get_order(order.order_id).status is OrderStatus.FILLED
    assert restarted.trading.get_quote(Market.US, "AAPL").sequence == 3
