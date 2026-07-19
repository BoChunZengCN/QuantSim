from datetime import UTC, datetime
from decimal import Decimal

from quantsim.comparison.window import SourceMetrics
from quantsim.quality.config import QualityConfig
from quantsim.quality.scoring import QualityState, score_source


def test_scores_all_four_components() -> None:
    metrics = SourceMetrics(
        source_id="sim-1",
        latest_price=Decimal("100"),
        last_event_at=datetime.now(UTC),
        p95_latency_ms=100,
        completeness_percent=Decimal("100"),
        deviation_percent=Decimal("0"),
        sequence_gaps=0,
        sample_count=10,
        is_recent=True,
    )

    score = score_source(metrics, QualityConfig(), comparable_sources=3)

    assert score.total == Decimal("100")
    assert score.state is QualityState.HEALTHY
    assert score.confidence == "high"


def test_accuracy_is_not_penalized_when_evidence_is_insufficient() -> None:
    metrics = SourceMetrics(
        source_id="sim-1",
        latest_price=Decimal("100"),
        last_event_at=datetime.now(UTC),
        p95_latency_ms=100,
        completeness_percent=Decimal("100"),
        deviation_percent=None,
        sequence_gaps=0,
        sample_count=2,
        is_recent=True,
    )

    score = score_source(metrics, QualityConfig(), comparable_sources=1)

    assert score.total == Decimal("100")
    assert score.confidence == "low"
