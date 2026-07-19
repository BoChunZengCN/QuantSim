import asyncio
import random
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field, field_validator

from quantsim.market_data.models import MarketEvent, QuoteEvent, TradeEvent

CENT = Decimal("0.01")


class SourceConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    market: str = "US"
    symbols: list[str] = Field(default_factory=list)
    initial_price: Decimal = Field(default=Decimal("100.00"), gt=0)
    events_per_second: int = Field(default=2, ge=1, le=1000)
    volatility: Decimal = Field(default=Decimal("0.001"), ge=0, le=Decimal("0.25"))
    seed: int = 1

    @field_validator("market")
    @classmethod
    def normalize_market(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("symbols")
    @classmethod
    def normalize_symbols(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(value.strip().upper() for value in values if value.strip()))


class MockDataSource:
    def __init__(self, config: SourceConfig) -> None:
        self.config = config
        self._random = random.Random(config.seed)
        self._prices = {symbol: config.initial_price for symbol in config.symbols}
        self._sequences = {symbol: 0 for symbol in config.symbols}

    def events(self) -> AsyncIterator[MarketEvent]:
        return self._event_stream()

    async def _event_stream(self) -> AsyncIterator[MarketEvent]:
        if not self.config.symbols:
            raise RuntimeError("mock data source requires at least one subscribed symbol")

        event_index = 0
        while True:
            symbol = self.config.symbols[event_index % len(self.config.symbols)]
            self._sequences[symbol] += 1
            sequence = self._sequences[symbol]
            price = self._next_price(symbol)
            timestamp = datetime.now(UTC)
            event_type = "quote" if event_index % 2 == 0 else "trade"
            event_id = sha256(
                f"{self.config.id}:{symbol}:{sequence}:{event_type}".encode()
            ).hexdigest()

            if event_type == "quote":
                spread = max(CENT, (price * Decimal("0.0002")).quantize(CENT))
                event: MarketEvent = QuoteEvent(
                    event_id=event_id,
                    source_id=self.config.id,
                    market=self.config.market,
                    symbol=symbol,
                    source_timestamp=timestamp,
                    received_timestamp=timestamp,
                    sequence=sequence,
                    bid_price=(price - spread).quantize(CENT),
                    bid_size=Decimal(self._random.randint(1, 500)),
                    ask_price=(price + spread).quantize(CENT),
                    ask_size=Decimal(self._random.randint(1, 500)),
                )
            else:
                event = TradeEvent(
                    event_id=event_id,
                    source_id=self.config.id,
                    market=self.config.market,
                    symbol=symbol,
                    source_timestamp=timestamp,
                    received_timestamp=timestamp,
                    sequence=sequence,
                    price=price,
                    quantity=Decimal(self._random.randint(1, 500)),
                )

            event_index += 1
            yield event
            await asyncio.sleep(1 / self.config.events_per_second)

    def _next_price(self, symbol: str) -> Decimal:
        shock = Decimal(str(self._random.uniform(-1.0, 1.0))) * self.config.volatility
        price = max(CENT, self._prices[symbol] * (Decimal("1") + shock))
        self._prices[symbol] = price.quantize(CENT)
        return self._prices[symbol]
