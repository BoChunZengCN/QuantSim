from typing import Protocol

from quantsim.market_data.models import MarketEvent


class HotStateStore(Protocol):
    async def put(self, event: MarketEvent) -> None: ...

    async def latest(self, market: str, symbol: str) -> MarketEvent | None: ...


class HistoryStore(Protocol):
    async def append(self, event: MarketEvent) -> None: ...

    async def query(self, market: str, symbol: str) -> list[MarketEvent]: ...
