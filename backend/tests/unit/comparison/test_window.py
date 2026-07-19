from datetime import UTC, datetime, timedelta
from decimal import Decimal

from quantsim.comparison.window import ComparisonEngine
from quantsim.market_data.models import QuoteEvent


def quote(
    source_id: str,
    price: str,
    *,
    sequence: int = 1,
    latency_ms: int = 20,
    now: datetime,
) -> QuoteEvent:
    mid = Decimal(price)
    return QuoteEvent(
        event_id=f"{source_id}-{sequence}",
        source_id=source_id,
        market="US",
        symbol="AAPL",
        source_timestamp=now - timedelta(milliseconds=latency_ms),
        received_timestamp=now,
        sequence=sequence,
        bid_price=mid - Decimal("0.01"),
        bid_size=Decimal("10"),
        ask_price=mid + Decimal("0.01"),
        ask_size=Decimal("12"),
    )


def test_uses_healthy_source_median_as_default_benchmark() -> None:
    now = datetime(2026, 7, 19, 10, tzinfo=UTC)
    engine = ComparisonEngine()
    for source, price in [("a", "99"), ("b", "100"), ("c", "105")]:
        engine.record(quote(source, price, now=now))

    snapshot = engine.snapshot("US", "AAPL", now=now)

    assert snapshot.benchmark.price == Decimal("100")
    assert snapshot.benchmark.source_id is None
    assert snapshot.sources["c"].deviation_percent == Decimal("5")


def test_prefers_explicit_healthy_benchmark_and_falls_back_when_stale() -> None:
    now = datetime(2026, 7, 19, 10, tzinfo=UTC)
    engine = ComparisonEngine()
    engine.set_benchmark("US", "AAPL", "a")
    engine.record(quote("a", "99", now=now))
    engine.record(quote("b", "101", now=now))

    explicit = engine.snapshot("US", "AAPL", now=now)
    stale = engine.snapshot("US", "AAPL", now=now + timedelta(seconds=11))

    assert explicit.benchmark.source_id == "a"
    assert explicit.benchmark.price == Decimal("99")
    assert stale.benchmark.price is None


def test_calculates_p95_and_sequence_completeness() -> None:
    now = datetime(2026, 7, 19, 10, tzinfo=UTC)
    engine = ComparisonEngine()
    for sequence, latency in [(1, 10), (2, 20), (4, 100)]:
        engine.record(quote("a", "100", sequence=sequence, latency_ms=latency, now=now))

    metrics = engine.snapshot("US", "AAPL", now=now).sources["a"]

    assert metrics.p95_latency_ms == 100
    assert metrics.sequence_gaps == 1
    assert metrics.completeness_percent == Decimal("75")


def test_runtime_configuration_changes_recency_threshold() -> None:
    now = datetime(2026, 7, 19, 10, tzinfo=UTC)
    engine = ComparisonEngine(no_data_timeout_seconds=10)
    engine.record(quote("a", "100", now=now))

    assert not engine.snapshot(
        "US", "AAPL", now=now + timedelta(seconds=15)
    ).sources["a"].is_recent

    engine.configure(window_seconds=300, no_data_timeout_seconds=20)

    assert engine.snapshot(
        "US", "AAPL", now=now + timedelta(seconds=15)
    ).sources["a"].is_recent
