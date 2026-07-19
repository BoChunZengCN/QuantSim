from quantsim.market_data.models import MarketEvent
from quantsim.streaming.kafka import decode_event, encode_event


class RedisHotState:
    def __init__(self, client: object) -> None:
        self._client = client

    async def put(self, event: MarketEvent) -> None:
        await self._client.set(self._key(event.market, event.symbol), encode_event(event))

    async def latest(self, market: str, symbol: str) -> MarketEvent | None:
        payload = await self._client.get(self._key(market, symbol))
        return decode_event(payload) if payload else None

    @staticmethod
    def _key(market: str, symbol: str) -> str:
        return f"market:latest:{market.upper()}:{symbol.upper()}"
