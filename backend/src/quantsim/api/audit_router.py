from datetime import datetime

from fastapi import APIRouter, Depends, Query

from quantsim.api.dependencies import ApplicationServices
from quantsim.api.router import services
from quantsim.persistence.audit import AuditPage
from quantsim.persistence.models import AuditEvent

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("/events")
def audit_events(
    account_id: str | None = None,
    market: str | None = None,
    symbol: str | None = None,
    order_id: str | None = None,
    event_type: str | None = None,
    result: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    cursor: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    app: ApplicationServices = Depends(services),
) -> AuditPage:
    return app.audit.list_events(
        account_id=account_id,
        market=market,
        symbol=symbol,
        order_id=order_id,
        event_type=event_type,
        result=result,
        start=start,
        end=end,
        cursor=cursor,
        limit=limit,
    )


@router.get("/traces/{trace_id}")
def audit_trace(
    trace_id: str, app: ApplicationServices = Depends(services)
) -> list[AuditEvent]:
    return app.audit.get_trace(trace_id)
