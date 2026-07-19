import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from quantsim.quality.config import QualityConfig
from quantsim.quality.scoring import QualityScore, QualityState
from quantsim.routing.models import RoutingState
from quantsim.routing.service import RoutingService


def score(
    source_id: str,
    total: str,
    *,
    state: QualityState = QualityState.HEALTHY,
    latency: int = 50,
    deviation: str = "0",
) -> QualityScore:
    return QualityScore(
        source_id=source_id,
        total=Decimal(total),
        availability=Decimal("100"),
        latency=Decimal("100"),
        completeness=Decimal("100"),
        accuracy=Decimal("100"),
        state=state,
        confidence="high",
        p95_latency_ms=latency,
        deviation_percent=Decimal(deviation),
    )


async def test_offline_primary_switches_to_best_healthy_backup() -> None:
    routing = RoutingService()
    now = datetime(2026, 7, 19, tzinfo=UTC)
    await routing.assign("US", "AAPL", "a")

    result = await routing.evaluate(
        "US",
        "AAPL",
        {
            "a": score("a", "40", state=QualityState.OFFLINE),
            "b": score("b", "80", latency=30),
            "c": score("c", "80", latency=20),
        },
        QualityConfig(),
        config_version=1,
        now=now,
    )

    assert result.primary_source_id == "c"
    assert result.state is RoutingState.ACTIVE
    assert routing.switches[-1].reason == "primary_offline"


async def test_three_low_score_periods_trigger_switch() -> None:
    routing = RoutingService()
    now = datetime(2026, 7, 19, tzinfo=UTC)
    await routing.assign("US", "AAPL", "a")
    scores = {"a": score("a", "55", state=QualityState.DEGRADED), "b": score("b", "80")}

    for offset in range(2):
        snapshot = await routing.evaluate(
            "US", "AAPL", scores, QualityConfig(), config_version=1, now=now + timedelta(seconds=offset * 10)
        )
        assert snapshot.primary_source_id == "a"

    switched = await routing.evaluate(
        "US", "AAPL", scores, QualityConfig(), config_version=1, now=now + timedelta(seconds=20)
    )
    assert switched.primary_source_id == "b"


async def test_no_healthy_backup_suspends_output() -> None:
    routing = RoutingService()
    await routing.assign("US", "AAPL", "a")

    snapshot = await routing.evaluate(
        "US",
        "AAPL",
        {"a": score("a", "0", state=QualityState.OFFLINE)},
        QualityConfig(),
        config_version=1,
        now=datetime.now(UTC),
    )

    assert snapshot.state is RoutingState.SUSPENDED
    assert snapshot.primary_source_id is None


async def test_recovered_old_primary_does_not_switch_back() -> None:
    routing = RoutingService()
    now = datetime.now(UTC)
    await routing.assign("US", "AAPL", "a")
    await routing.evaluate(
        "US",
        "AAPL",
        {"a": score("a", "0", state=QualityState.OFFLINE), "b": score("b", "80")},
        QualityConfig(),
        config_version=1,
        now=now,
    )

    later = await routing.evaluate(
        "US",
        "AAPL",
        {"a": score("a", "99"), "b": score("b", "80")},
        QualityConfig(),
        config_version=1,
        now=now + timedelta(seconds=60),
    )

    assert later.primary_source_id == "b"


async def test_concurrent_offline_triggers_create_one_switch() -> None:
    routing = RoutingService()
    now = datetime.now(UTC)
    await routing.assign("US", "AAPL", "a")
    scores = {"a": score("a", "0", state=QualityState.OFFLINE), "b": score("b", "80")}

    await asyncio.gather(
        *[
            routing.evaluate(
                "US", "AAPL", scores, QualityConfig(), config_version=1, now=now
            )
            for _ in range(5)
        ]
    )

    assert len(routing.switches) == 1
