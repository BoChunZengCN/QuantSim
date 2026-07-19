from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from quantsim.comparison.window import ComparisonEngine, ComparisonSnapshot
from quantsim.market_data.models import MarketEvent
from quantsim.quality.config import ConfigRegistry
from quantsim.quality.scoring import QualityScore, score_source
from quantsim.routing.models import RoutingSnapshot
from quantsim.routing.service import RoutingService
from quantsim.streaming.ports import InMemoryEventBus


class MultiSourceSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    comparison: ComparisonSnapshot
    scores: dict[str, QualityScore]
    routing: RoutingSnapshot


class ComparisonCoordinator:
    def __init__(
        self,
        *,
        configs: ConfigRegistry,
        routing: RoutingService,
        selected_bus: InMemoryEventBus,
    ) -> None:
        self.configs = configs
        self.routing = routing
        self.selected_bus = selected_bus
        global_config = configs.global_config
        self.engine = ComparisonEngine(
            window_seconds=global_config.window_seconds,
            no_data_timeout_seconds=global_config.no_data_timeout_seconds,
        )
        self._latest: dict[tuple[str, str], MultiSourceSnapshot] = {}

    async def handle(self, event: MarketEvent) -> None:
        self._sync_engine_config()
        self.engine.record(event)
        snapshot = self.engine.snapshot(
            event.market, event.symbol, now=event.received_timestamp
        )
        comparable = sum(1 for metrics in snapshot.sources.values() if metrics.is_recent)
        scores = {
            source_id: score_source(
                metrics,
                self.configs.effective(source_id),
                comparable_sources=comparable,
            )
            for source_id, metrics in snapshot.sources.items()
        }
        routing = await self.routing.evaluate(
            event.market,
            event.symbol,
            scores,
            self.configs.global_config,
            config_version=self.configs.version,
            now=event.received_timestamp,
        )
        self._latest[(event.market, event.symbol)] = MultiSourceSnapshot(
            comparison=snapshot,
            scores=scores,
            routing=routing,
        )
        selected = self.routing.selected(event)
        if selected is not None:
            await self.selected_bus.publish(selected)

    def snapshot(
        self, market: str, symbol: str, *, now: datetime | None = None
    ) -> MultiSourceSnapshot:
        self._sync_engine_config()
        key = (market.upper(), symbol.upper())
        if key in self._latest:
            return self._latest[key]
        comparison = self.engine.snapshot(
            key[0], key[1], now=now or datetime.now(UTC)
        )
        return MultiSourceSnapshot(
            comparison=comparison,
            scores={},
            routing=self.routing.get(*key),
        )

    def set_benchmark(
        self, market: str, symbol: str, source_id: str | None
    ) -> str | None:
        self.engine.set_benchmark(market, symbol, source_id)
        return source_id

    def _sync_engine_config(self) -> None:
        global_config = self.configs.global_config
        self.engine.configure(
            window_seconds=global_config.window_seconds,
            no_data_timeout_seconds=global_config.no_data_timeout_seconds,
        )
