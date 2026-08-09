from datetime import UTC, datetime, timedelta

from quantsim.persistence.audit import AuditQueryService
from quantsim.persistence.models import AuditEvent
from quantsim.trading.repository import InMemoryTradingRepository


def audit_event(index: int) -> AuditEvent:
    return AuditEvent(
        audit_id=f"audit-{index:03d}",
        trace_id=f"trace-{index:03d}",
        sequence=1,
        event_type="ORDER_CREATED",
        occurred_at=datetime(2026, 7, 22, tzinfo=UTC) + timedelta(seconds=index),
        message=f"event {index}",
    )


def test_cursor_returns_every_event_without_overlap() -> None:
    repository = InMemoryTradingRepository()
    repository.audit_events.extend(audit_event(index) for index in range(5))
    audit = AuditQueryService(repository)

    first = audit.list_events(limit=2)
    second = audit.list_events(limit=2, cursor=first.next_cursor)
    third = audit.list_events(limit=2, cursor=second.next_cursor)

    assert first.next_cursor is not None
    assert first.next_cursor != first.items[-1].audit_id
    assert [item.audit_id for item in first.items + second.items + third.items] == [
        "audit-004",
        "audit-003",
        "audit-002",
        "audit-001",
        "audit-000",
    ]
    assert third.next_cursor is None
