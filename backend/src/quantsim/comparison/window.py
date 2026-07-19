from collections import defaultdict, deque
from datetime import datetime, timedelta
from decimal import Decimal
from math import ceil
from statistics import median

from pydantic import BaseModel, ConfigDict

from quantsim.market_data.models import MarketEvent, QuoteEvent


class SourceMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    latest_price: Decimal
    last_event_at: datetime
    p95_latency_ms: int
    completeness_percent: Decimal
    deviation_percent: Decimal | None
    sequence_gaps: int
    sample_count: int
    is_recent: bool


class Benchmark(BaseModel):
    model_config = ConfigDict(frozen=True)

    price: Decimal | None
    source_id: str | None
    confidence: str


class ComparisonSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    market: str
    symbol: str
    benchmark: Benchmark
    sources: dict[str, SourceMetrics]


class _Sample(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    price: Decimal
    sequence: int
    event_at: datetime
    latency_ms: int


class ComparisonEngine:
    def __init__(self, *, window_seconds: int = 300, no_data_timeout_seconds: int = 10) -> None:
        self._window = timedelta(seconds=window_seconds)
        self._timeout = timedelta(seconds=no_data_timeout_seconds)
        self._samples: dict[tuple[str, str, str], deque[_Sample]] = defaultdict(deque)
        self._benchmarks: dict[tuple[str, str], str] = {}

    def configure(self, *, window_seconds: int, no_data_timeout_seconds: int) -> None:
        self._window = timedelta(seconds=window_seconds)
        self._timeout = timedelta(seconds=no_data_timeout_seconds)

    def set_benchmark(self, market: str, symbol: str, source_id: str | None) -> None:
        key = (market.upper(), symbol.upper())
        if source_id is None:
            self._benchmarks.pop(key, None)
        else:
            self._benchmarks[key] = source_id

    def record(self, event: MarketEvent) -> None:
        price = self._price(event)
        latency = max(
            0, round((event.received_timestamp - event.source_timestamp).total_seconds() * 1000)
        )
        self._samples[(event.market, event.symbol, event.source_id)].append(
            _Sample(
                source_id=event.source_id,
                price=price,
                sequence=event.sequence,
                event_at=event.received_timestamp,
                latency_ms=latency,
            )
        )
        self._evict(event.received_timestamp)

    def snapshot(self, market: str, symbol: str, *, now: datetime) -> ComparisonSnapshot:
        normalized = (market.upper(), symbol.upper())
        self._evict(now)
        raw: dict[str, tuple[deque[_Sample], bool]] = {}
        for (sample_market, sample_symbol, source_id), samples in self._samples.items():
            if (sample_market, sample_symbol) == normalized and samples:
                raw[source_id] = (samples, now - samples[-1].event_at <= self._timeout)

        recent_prices = {
            source_id: samples[-1].price
            for source_id, (samples, is_recent) in raw.items()
            if is_recent
        }
        benchmark_source = self._benchmarks.get(normalized)
        if benchmark_source in recent_prices:
            benchmark = Benchmark(
                price=recent_prices[benchmark_source],
                source_id=benchmark_source,
                confidence="high",
            )
        elif recent_prices:
            benchmark = Benchmark(
                price=Decimal(median(recent_prices.values())),
                source_id=None,
                confidence="high" if len(recent_prices) >= 2 else "low",
            )
        else:
            benchmark = Benchmark(price=None, source_id=None, confidence="none")

        metrics: dict[str, SourceMetrics] = {}
        for source_id, (samples, is_recent) in raw.items():
            ordered_latencies = sorted(sample.latency_ms for sample in samples)
            p95_index = max(0, ceil(len(ordered_latencies) * 0.95) - 1)
            sequences = [sample.sequence for sample in samples]
            expected = max(sequences) - min(sequences) + 1
            gaps = max(0, expected - len(set(sequences)))
            completeness = (
                Decimal(len(set(sequences))) / Decimal(expected) * 100
                if expected
                else Decimal("100")
            )
            latest_price = samples[-1].price
            deviation = (
                abs(latest_price - benchmark.price) / benchmark.price * 100
                if benchmark.price
                else None
            )
            metrics[source_id] = SourceMetrics(
                source_id=source_id,
                latest_price=latest_price,
                last_event_at=samples[-1].event_at,
                p95_latency_ms=ordered_latencies[p95_index],
                completeness_percent=completeness.quantize(Decimal("0.01")),
                deviation_percent=deviation.quantize(Decimal("0.0001"))
                if deviation is not None
                else None,
                sequence_gaps=gaps,
                sample_count=len(samples),
                is_recent=is_recent,
            )

        return ComparisonSnapshot(
            market=normalized[0],
            symbol=normalized[1],
            benchmark=benchmark,
            sources=metrics,
        )

    def _evict(self, now: datetime) -> None:
        cutoff = now - self._window
        for samples in self._samples.values():
            while samples and samples[0].event_at < cutoff:
                samples.popleft()

    @staticmethod
    def _price(event: MarketEvent) -> Decimal:
        if isinstance(event, QuoteEvent):
            return (event.bid_price + event.ask_price) / 2
        return event.price
