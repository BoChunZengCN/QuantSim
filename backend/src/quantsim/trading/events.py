from collections.abc import Callable

from pydantic import BaseModel

TradingEventHandler = Callable[[str, BaseModel], None]


class InMemoryTradingEventBus:
    def __init__(self) -> None:
        self._subscribers: list[TradingEventHandler] = []

    def subscribe(self, handler: TradingEventHandler) -> None:
        self._subscribers.append(handler)

    def publish(self, event_type: str, data: BaseModel) -> None:
        for handler in tuple(self._subscribers):
            handler(event_type, data)
