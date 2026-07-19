import asyncio
from dataclasses import dataclass
from typing import Any, Coroutine

from quantsim.comparison.service import ComparisonCoordinator
from quantsim.market_data.service import SourceService
from quantsim.monitoring.quality import EventValidator
from quantsim.quality.config import ConfigRegistry
from quantsim.routing.service import RoutingService
from quantsim.storage.memory import InMemoryHistory, InMemoryHotState
from quantsim.streaming.ports import InMemoryEventBus, Pipeline


@dataclass
class ApplicationServices:
    sources: SourceService
    bus: InMemoryEventBus
    hot: InMemoryHotState
    history: InMemoryHistory
    validator: EventValidator
    pipeline: Pipeline
    configs: ConfigRegistry
    routing: RoutingService
    comparison: ComparisonCoordinator
    selected_bus: InMemoryEventBus

    def run(self, operation: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run(operation)


def build_services() -> ApplicationServices:
    bus = InMemoryEventBus()
    hot = InMemoryHotState()
    history = InMemoryHistory()
    validator = EventValidator()
    pipeline = Pipeline(bus, hot, history, validator)
    configs = ConfigRegistry()
    routing = RoutingService()
    selected_bus = InMemoryEventBus()
    comparison = ComparisonCoordinator(
        configs=configs,
        routing=routing,
        selected_bus=selected_bus,
    )
    bus.subscribe(comparison.handle)
    return ApplicationServices(
        sources=SourceService(event_handler=pipeline.handle),
        bus=bus,
        hot=hot,
        history=history,
        validator=validator,
        pipeline=pipeline,
        configs=configs,
        routing=routing,
        comparison=comparison,
        selected_bus=selected_bus,
    )
