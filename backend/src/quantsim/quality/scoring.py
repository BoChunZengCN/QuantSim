from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from quantsim.comparison.window import SourceMetrics
from quantsim.quality.config import QualityConfig


class QualityState(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class QualityScore(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    total: Decimal
    availability: Decimal
    latency: Decimal
    completeness: Decimal
    accuracy: Decimal
    state: QualityState
    confidence: str
    p95_latency_ms: int
    deviation_percent: Decimal | None


def score_source(
    metrics: SourceMetrics,
    config: QualityConfig,
    *,
    comparable_sources: int,
) -> QualityScore:
    availability = Decimal("100") if metrics.is_recent else Decimal("0")
    latency = _latency_score(metrics.p95_latency_ms, config)
    completeness = max(Decimal("0"), min(Decimal("100"), metrics.completeness_percent))
    confidence = "high" if comparable_sources >= 2 else "low"
    if metrics.deviation_percent is None or comparable_sources < 2:
        accuracy = Decimal("100")
    else:
        accuracy = max(
            Decimal("0"),
            Decimal("100")
            - metrics.deviation_percent
            / Decimal(str(config.price_deviation_limit_percent))
            * Decimal("100"),
        )

    weights = config.weights
    total = (
        availability * weights.availability
        + latency * weights.latency
        + completeness * weights.completeness
        + accuracy * weights.accuracy
    ) / Decimal("100")
    total = total.quantize(Decimal("0.01"))

    if not metrics.is_recent:
        state = QualityState.OFFLINE
    elif total < config.degraded_score:
        state = QualityState.DEGRADED
    elif comparable_sources < 2:
        state = QualityState.INSUFFICIENT_EVIDENCE
    else:
        state = QualityState.HEALTHY

    return QualityScore(
        source_id=metrics.source_id,
        total=total,
        availability=availability,
        latency=latency.quantize(Decimal("0.01")),
        completeness=completeness.quantize(Decimal("0.01")),
        accuracy=accuracy.quantize(Decimal("0.01")),
        state=state,
        confidence=confidence,
        p95_latency_ms=metrics.p95_latency_ms,
        deviation_percent=metrics.deviation_percent,
    )


def _latency_score(latency_ms: int, config: QualityConfig) -> Decimal:
    if latency_ms <= config.latency_good_ms:
        return Decimal("100")
    if latency_ms >= config.latency_bad_ms:
        return Decimal("0")
    span = config.latency_bad_ms - config.latency_good_ms
    position = latency_ms - config.latency_good_ms
    return Decimal("100") * (Decimal(span - position) / Decimal(span))
