import inspect
from collections.abc import Awaitable, Callable

from quantsim.market_data.models import MarketEvent
from quantsim.monitoring.models import ValidationResult
from quantsim.monitoring.quality import EventValidator
from quantsim.storage.ports import HistoryStore, HotStateStore

EventHandler = Callable[[MarketEvent], object | Awaitable[object]]


class InMemoryEventBus:
    def __init__(self) -> None:
        self._subscribers: list[EventHandler] = []

    def subscribe(self, handler: EventHandler) -> None:
        self._subscribers.append(handler)

    async def publish(self, event: MarketEvent) -> None:
        for handler in tuple(self._subscribers):
            result = handler(event)
            if inspect.isawaitable(result):
                await result


class Pipeline:
    def __init__(
        self,
        bus: InMemoryEventBus,
        hot: HotStateStore,
        history: HistoryStore,
        validator: EventValidator,
    ) -> None:
        self.bus = bus
        self.hot = hot
        self.history = history
        self.validator = validator

    async def handle(self, event: MarketEvent) -> ValidationResult:
        result = self.validator.validate(event)
        if not result.accepted:
            return result
        await self.history.append(event)
        await self.hot.put(event)
        await self.bus.publish(event)
        return result
