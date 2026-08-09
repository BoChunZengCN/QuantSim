import asyncio
from dataclasses import dataclass
from typing import Any, Coroutine

from quantsim.comparison.service import ComparisonCoordinator
from quantsim.market_data.service import SourceService
from quantsim.monitoring.quality import EventValidator
from quantsim.persistence.database import Database
from quantsim.persistence.audit import AuditQueryService
from quantsim.persistence.repository import SqliteTradingRepository
from quantsim.portfolio.service import PortfolioService
from quantsim.quality.config import ConfigRegistry
from quantsim.routing.service import RoutingService
from quantsim.storage.memory import InMemoryHistory, InMemoryHotState
from quantsim.streaming.ports import InMemoryEventBus, Pipeline
from quantsim.trading.coordinator import TradingCoordinator
from quantsim.trading.events import InMemoryTradingEventBus
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService
from quantsim.shared.config import Settings, get_settings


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
    trading: TradingService
    trading_coordinator: TradingCoordinator
    trading_events: InMemoryTradingEventBus
    database: Database | None
    portfolio: PortfolioService
    audit: AuditQueryService

    def run(self, operation: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run(operation)


def build_services(
    settings: Settings | None = None, *, persistent: bool = False
) -> ApplicationServices:
    active_settings = settings or get_settings()
    bus = InMemoryEventBus()
    hot = InMemoryHotState()
    history = InMemoryHistory()
    validator = EventValidator()
    pipeline = Pipeline(bus, hot, history, validator)
    configs = ConfigRegistry()
    selected_bus = InMemoryEventBus()
    database = (
        Database(active_settings.database_path, active_settings.backup_dir)
        if persistent
        else None
    )
    trading_repository = (
        SqliteTradingRepository(database)
        if database is not None
        else InMemoryTradingRepository()
    )
    routing = RoutingService(
        restored_routes=trading_repository.list_routing_snapshots(),
        state_handler=trading_repository.save_routing_snapshot,
    )
    comparison = ComparisonCoordinator(
        configs=configs,
        routing=routing,
        selected_bus=selected_bus,
    )
    trading_events = InMemoryTradingEventBus()
    trading = TradingService(trading_repository, trading_events)
    portfolio = PortfolioService(trading_repository)
    audit = AuditQueryService(trading_repository)
    trading_coordinator = TradingCoordinator(trading, portfolio)
    bus.subscribe(comparison.handle)
    selected_bus.subscribe(trading_coordinator.handle)
    sources = SourceService(
        event_handler=pipeline.handle,
        restored_states=trading_repository.list_simulator_states(),
        state_handler=trading_repository.save_simulator_state,
    )
    return ApplicationServices(
        sources=sources,
        bus=bus,
        hot=hot,
        history=history,
        validator=validator,
        pipeline=pipeline,
        configs=configs,
        routing=routing,
        comparison=comparison,
        selected_bus=selected_bus,
        trading=trading,
        trading_coordinator=trading_coordinator,
        trading_events=trading_events,
        database=database,
        portfolio=portfolio,
        audit=audit,
    )
