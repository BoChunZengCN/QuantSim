import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum

from quantsim.market_data.models import MarketEvent
from quantsim.market_data.simulator import MockDataSource, SimulatorState, SourceConfig


class SourceState(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    STOPPED = "stopped"


class InvalidSourceTransition(ValueError):
    pass


class SourceNotFound(KeyError):
    pass


@dataclass(frozen=True)
class SourceSnapshot:
    id: str
    name: str
    market: str
    state: SourceState
    symbols: tuple[str, ...]


@dataclass
class _SourceRecord:
    config: SourceConfig
    state: SourceState
    symbols: set[str]
    task: asyncio.Task[None] | None = None
    running: asyncio.Event | None = None
    injections: set[str] | None = None
    source: MockDataSource | None = None

    def snapshot(self) -> SourceSnapshot:
        return SourceSnapshot(
            id=self.config.id,
            name=self.config.name,
            market=self.config.market,
            state=self.state,
            symbols=tuple(sorted(self.symbols)),
        )


class SourceService:
    def __init__(
        self,
        event_handler: Callable[[MarketEvent], Awaitable[object]] | None = None,
        *,
        restored_states: list[SimulatorState] | None = None,
        state_handler: Callable[[SimulatorState], None] | None = None,
    ) -> None:
        self._sources: dict[str, _SourceRecord] = {}
        self._lock = asyncio.Lock()
        self._event_handler = event_handler
        self._state_handler = state_handler
        for state in restored_states or []:
            source = MockDataSource(state.config)
            source.restore_state(state)
            restored_state = (
                SourceState.STOPPED
                if state.source_status == SourceState.STOPPED.value
                else SourceState.PAUSED
            )
            self._sources[state.source_id] = _SourceRecord(
                config=state.config,
                state=restored_state,
                symbols=set(state.config.symbols),
                injections=set(),
                source=source,
            )

    async def create(self, config: SourceConfig) -> SourceSnapshot:
        async with self._lock:
            if config.id in self._sources:
                raise ValueError(f"source already exists: {config.id}")
            record = _SourceRecord(
                config,
                SourceState.CREATED,
                set(config.symbols),
                injections=set(),
                source=MockDataSource(config),
            )
            self._sources[config.id] = record
            self._persist(record)
            return record.snapshot()

    async def get(self, source_id: str) -> SourceSnapshot:
        async with self._lock:
            return self._record(source_id).snapshot()

    async def list(self) -> list[SourceSnapshot]:
        async with self._lock:
            return [record.snapshot() for record in self._sources.values()]

    async def add_subscription(self, source_id: str, symbol: str) -> SourceSnapshot:
        async with self._lock:
            record = self._record(source_id)
            record.symbols.add(symbol.strip().upper())
            if record.source is not None:
                record.source.set_symbols(sorted(record.symbols))
                record.config = record.source.config
            self._persist(record)
            return record.snapshot()

    async def remove_subscription(self, source_id: str, symbol: str) -> SourceSnapshot:
        async with self._lock:
            record = self._record(source_id)
            record.symbols.discard(symbol.strip().upper())
            if record.source is not None:
                record.source.set_symbols(sorted(record.symbols))
                record.config = record.source.config
            self._persist(record)
            return record.snapshot()

    async def start(self, source_id: str) -> SourceSnapshot:
        async with self._lock:
            record = self._record(source_id)
            if record.state is SourceState.RUNNING:
                return record.snapshot()
            if record.state is not SourceState.CREATED:
                raise InvalidSourceTransition(
                    f"{record.state} cannot transition to {SourceState.RUNNING}"
                )
            if not record.symbols:
                raise InvalidSourceTransition("source requires at least one subscription")
            record.state = SourceState.RUNNING
            if self._event_handler is not None:
                record.running = asyncio.Event()
                record.running.set()
                record.task = asyncio.create_task(self._produce(record))
            self._persist(record)
            return record.snapshot()

    async def pause(self, source_id: str) -> SourceSnapshot:
        snapshot = await self._transition(
            source_id, {SourceState.RUNNING}, SourceState.PAUSED, idempotent=SourceState.PAUSED
        )
        record = self._record(source_id)
        if record.running is not None:
            record.running.clear()
        self._persist(record)
        return snapshot

    async def resume(self, source_id: str) -> SourceSnapshot:
        snapshot = await self._transition(
            source_id, {SourceState.PAUSED}, SourceState.RUNNING, idempotent=SourceState.RUNNING
        )
        record = self._record(source_id)
        if (
            self._event_handler is not None
            and (record.task is None or record.task.done())
        ):
            record.running = asyncio.Event()
            record.running.set()
            record.task = asyncio.create_task(self._produce(record))
        elif record.running is not None:
            record.running.set()
        self._persist(record)
        return snapshot

    async def stop(self, source_id: str) -> SourceSnapshot:
        snapshot = await self._transition(
            source_id,
            {
                SourceState.CREATED,
                SourceState.RUNNING,
                SourceState.PAUSED,
                SourceState.DEGRADED,
                SourceState.OFFLINE,
            },
            SourceState.STOPPED,
            idempotent=SourceState.STOPPED,
        )
        record = self._record(source_id)
        if record.task is not None:
            record.task.cancel()
            await asyncio.gather(record.task, return_exceptions=True)
            record.task = None
        self._persist(record)
        return snapshot

    async def inject(self, source_id: str, injection: str) -> SourceSnapshot:
        if injection not in {"duplicate", "out_of_order", "delay"}:
            raise ValueError(f"unsupported injection: {injection}")
        async with self._lock:
            record = self._record(source_id)
            if record.injections is None:
                record.injections = set()
            record.injections.add(injection)
            return record.snapshot()

    async def _produce(self, record: _SourceRecord) -> None:
        source = record.source or MockDataSource(
            record.config.model_copy(update={"symbols": sorted(record.symbols)})
        )
        record.source = source
        try:
            async for event in source.events():
                if record.running is not None:
                    await record.running.wait()
                if self._event_handler is not None:
                    if record.injections and "delay" in record.injections:
                        record.injections.discard("delay")
                        await asyncio.sleep(1)
                    if record.injections and "out_of_order" in record.injections:
                        record.injections.discard("out_of_order")
                        event = event.model_copy(
                            update={
                                "event_id": f"{event.event_id}-out-of-order",
                                "sequence": max(0, event.sequence - 1),
                            }
                        )
                    await self._event_handler(event)
                    if record.injections and "duplicate" in record.injections:
                        record.injections.discard("duplicate")
                        await self._event_handler(event)
                    self._persist(record)
        except asyncio.CancelledError:
            raise
        except Exception:
            record.state = SourceState.DEGRADED

    async def _transition(
        self,
        source_id: str,
        allowed: set[SourceState],
        target: SourceState,
        *,
        idempotent: SourceState,
    ) -> SourceSnapshot:
        async with self._lock:
            record = self._record(source_id)
            if record.state is idempotent:
                return record.snapshot()
            if record.state not in allowed:
                raise InvalidSourceTransition(f"{record.state} cannot transition to {target}")
            record.state = target
            return record.snapshot()

    def _record(self, source_id: str) -> _SourceRecord:
        try:
            return self._sources[source_id]
        except KeyError as error:
            raise SourceNotFound(source_id) from error

    def _persist(self, record: _SourceRecord) -> None:
        if self._state_handler is None or record.source is None:
            return
        self._state_handler(
            record.source.export_state(source_status=record.state.value)
        )
