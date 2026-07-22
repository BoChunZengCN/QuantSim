from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from quantsim.persistence.models import AuditEvent
from quantsim.trading.repository import InMemoryTradingRepository


class AuditPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[AuditEvent]
    next_cursor: str | None = None


class AuditQueryService:
    def __init__(self, repository: InMemoryTradingRepository) -> None:
        self.repository = repository

    def list_events(
        self,
        *,
        account_id: str | None = None,
        market: str | None = None,
        symbol: str | None = None,
        order_id: str | None = None,
        event_type: str | None = None,
        result: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        cursor: str | None = None,
        limit: int = 100,
    ) -> AuditPage:
        items = sorted(
            self.repository.audit_events,
            key=lambda item: (item.occurred_at, item.audit_id),
            reverse=True,
        )
        filtered = [
            item
            for item in items
            if (account_id is None or item.account_id == account_id)
            and (market is None or item.market == market.strip().upper())
            and (symbol is None or item.symbol == symbol.strip().upper())
            and (order_id is None or item.order_id == order_id)
            and (event_type is None or item.event_type == event_type)
            and (result is None or item.result.value == result)
            and (start is None or item.occurred_at >= start)
            and (end is None or item.occurred_at <= end)
        ]
        if cursor is not None:
            filtered = [item for item in filtered if item.audit_id != cursor][1:]
        page = filtered[:limit]
        next_cursor = page[-1].audit_id if len(filtered) > limit else None
        return AuditPage(items=page, next_cursor=next_cursor)

    def get_trace(self, trace_id: str) -> list[AuditEvent]:
        return self.repository.get_trace(trace_id)
