from decimal import Decimal

from quantsim.market_data.models import QuoteEvent, TradeEvent
from quantsim.market_data.simulator import MockDataSource, SourceConfig
from quantsim.persistence.database import Database
from quantsim.persistence.repository import SqliteTradingRepository
from quantsim.api.dependencies import build_services
from quantsim.shared.config import Settings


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


async def test_application_restores_saved_source_as_paused(tmp_path):
    settings = Settings(
        database_path=tmp_path / "application.db",
        backup_dir=tmp_path / "backups",
    )
    repository = SqliteTradingRepository(
        Database(settings.database_path, settings.backup_dir)
    )
    source = MockDataSource(
        SourceConfig(
            id="restored-source",
            name="Restored Source",
            market="US",
            symbols=["AAPL"],
            events_per_second=1000,
        )
    )
    await take(source, 1)
    repository.save_simulator_state(source.export_state(source_status="running"))

    services = build_services(settings, persistent=True)
    snapshots = await services.sources.list()

    assert len(snapshots) == 1
    assert snapshots[0].id == "restored-source"
    assert snapshots[0].state.value == "paused"
    assert snapshots[0].symbols == ("AAPL",)
