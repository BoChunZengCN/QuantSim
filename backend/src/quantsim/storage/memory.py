from quantsim.market_data.models import MarketEvent


class InMemoryHotState:
    def __init__(self) -> None:
        self._events: dict[tuple[str, str], MarketEvent] = {}

    async def put(self, event: MarketEvent) -> None:
        self._events[(event.market, event.symbol)] = event

    async def latest(self, market: str, symbol: str) -> MarketEvent | None:
        return self._events.get((market.upper(), symbol.upper()))


class InMemoryHistory:
    def __init__(self) -> None:
        self._events: list[MarketEvent] = []

    async def append(self, event: MarketEvent) -> None:
        self._events.append(event)

    async def query(self, market: str, symbol: str) -> list[MarketEvent]:
        normalized_market = market.upper()
        normalized_symbol = symbol.upper()
        return [
            event
            for event in self._events
            if event.market == normalized_market and event.symbol == normalized_symbol
        ]
