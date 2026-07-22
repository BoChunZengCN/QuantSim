import csv
import io
import json
from collections.abc import Iterator
from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from quantsim.api.dependencies import ApplicationServices
from quantsim.api.router import services

router = APIRouter(prefix="/api/exports", tags=["exports"])


def _csv_lines(header: list[str], rows: Iterator[list[object]]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    yield buffer.getvalue()
    for row in rows:
        buffer.seek(0)
        buffer.truncate(0)
        writer.writerow(row)
        yield buffer.getvalue()


@router.get("/audit.csv")
def export_audit(
    account_id: str | None = None,
    market: str | None = None,
    symbol: str | None = None,
    order_id: str | None = None,
    event_type: str | None = None,
    result: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    app: ApplicationServices = Depends(services),
) -> StreamingResponse:
    events = app.audit.iter_events(
        account_id=account_id,
        market=market,
        symbol=symbol,
        order_id=order_id,
        event_type=event_type,
        result=result,
        start=start,
        end=end,
    )
    rows = (
        [
            item.occurred_at.isoformat(),
            item.trace_id,
            item.sequence,
            item.event_type,
            item.actor_type.value,
            item.account_id or "",
            item.market or "",
            item.symbol or "",
            item.order_id or "",
            item.result.value,
            item.reason_code or "",
            item.message,
            json.dumps(item.metadata, ensure_ascii=False),
        ]
        for item in events
    )
    header = [
        "occurred_at",
        "trace_id",
        "sequence",
        "event_type",
        "actor_type",
        "account_id",
        "market",
        "symbol",
        "order_id",
        "result",
        "reason_code",
        "message",
        "metadata",
    ]
    return StreamingResponse(
        _csv_lines(header, rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=audit.csv"},
    )


@router.get("/ledger.csv")
def export_ledger(
    account_id: str | None = None,
    app: ApplicationServices = Depends(services),
) -> StreamingResponse:
    entries = [
        item
        for item in app.trading.repository.cash_ledger
        if account_id is None or item.account_id == account_id
    ]
    rows = (
        [
            item.occurred_at.isoformat(),
            item.trace_id,
            item.entry_id,
            item.account_id,
            item.order_id or "",
            item.entry_type,
            str(item.amount),
            str(item.balance_after),
        ]
        for item in entries
    )
    return StreamingResponse(
        _csv_lines(
            [
                "occurred_at",
                "trace_id",
                "entry_id",
                "account_id",
                "order_id",
                "entry_type",
                "amount",
                "balance_after",
            ],
            rows,
        ),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=ledger.csv"},
    )
