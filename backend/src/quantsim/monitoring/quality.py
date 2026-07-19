from collections import deque
from datetime import timedelta

from quantsim.market_data.models import MarketEvent
from quantsim.monitoring.models import QualitySnapshot, RejectReason, ValidationResult


class EventValidator:
    def __init__(
        self,
        *,
        max_latency: timedelta = timedelta(seconds=30),
        event_cache_size: int = 10_000,
    ) -> None:
        self._max_latency = max_latency
        self._event_cache_size = event_cache_size
        self._event_ids: set[str] = set()
        self._event_order: deque[str] = deque()
        self._last_sequence: dict[tuple[str, str], int] = {}
        self._accepted = 0
        self._duplicates = 0
        self._out_of_order = 0
        self._invalid = 0
        self._latency_ms: int | None = None

    def validate(self, event: MarketEvent) -> ValidationResult:
        if event.event_id in self._event_ids:
            self._duplicates += 1
            return ValidationResult(accepted=False, reason=RejectReason.DUPLICATE)

        key = (event.source_id, event.symbol)
        previous = self._last_sequence.get(key)
        if previous is not None and event.sequence <= previous:
            self._out_of_order += 1
            return ValidationResult(accepted=False, reason=RejectReason.OUT_OF_ORDER)

        latency = event.received_timestamp - event.source_timestamp
        if latency < timedelta(0) or latency > self._max_latency:
            self._invalid += 1
            return ValidationResult(accepted=False, reason=RejectReason.INVALID_TIMESTAMP)

        self._remember(event.event_id)
        self._last_sequence[key] = event.sequence
        self._accepted += 1
        self._latency_ms = round(latency.total_seconds() * 1000)
        return ValidationResult(accepted=True)

    def snapshot(self) -> QualitySnapshot:
        return QualitySnapshot(
            accepted=self._accepted,
            duplicates=self._duplicates,
            out_of_order=self._out_of_order,
            invalid=self._invalid,
            latency_ms=self._latency_ms,
        )

    def _remember(self, event_id: str) -> None:
        self._event_ids.add(event_id)
        self._event_order.append(event_id)
        while len(self._event_order) > self._event_cache_size:
            removed = self._event_order.popleft()
            self._event_ids.discard(removed)
