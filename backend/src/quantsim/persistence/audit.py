from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Iterator
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from quantsim.persistence.errors import InvalidAuditQuery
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
        self._validate_date_filter(start)
        self._validate_date_filter(end)
        decoded_cursor = None
        if cursor is not None:
            try:
                decoded_cursor = self._decode_cursor(cursor)
            except (
                binascii.Error,
                UnicodeDecodeError,
                json.JSONDecodeError,
                TypeError,
                ValueError,
            ) as error:
                raise InvalidAuditQuery("invalid audit cursor") from error
        items = self.repository.query_audit_events(
            account_id=account_id,
            market=market,
            symbol=symbol,
            order_id=order_id,
            event_type=event_type,
            result=result,
            start=start,
            end=end,
            cursor=decoded_cursor,
            limit=limit + 1,
        )
        page = items[:limit]
        next_cursor = self._encode_cursor(page[-1]) if len(items) > limit else None
        return AuditPage(items=page, next_cursor=next_cursor)

    def iter_events(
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
        batch_size: int = 500,
    ) -> Iterator[AuditEvent]:
        cursor: str | None = None
        while True:
            page = self.list_events(
                account_id=account_id,
                market=market,
                symbol=symbol,
                order_id=order_id,
                event_type=event_type,
                result=result,
                start=start,
                end=end,
                cursor=cursor,
                limit=batch_size,
            )
            yield from page.items
            if page.next_cursor is None:
                return
            cursor = page.next_cursor

    def get_trace(self, trace_id: str) -> list[AuditEvent]:
        return self.repository.get_trace(trace_id)

    @staticmethod
    def _encode_cursor(event: AuditEvent) -> str:
        payload = json.dumps(
            [event.occurred_at.isoformat(), event.audit_id],
            separators=(",", ":"),
        ).encode()
        return base64.urlsafe_b64encode(payload).decode().rstrip("=")

    @staticmethod
    def _decode_cursor(cursor: str) -> tuple[datetime, str]:
        padding = "=" * (-len(cursor) % 4)
        payload = json.loads(
            base64.urlsafe_b64decode(cursor + padding).decode()
        )
        if (
            not isinstance(payload, list)
            or len(payload) != 2
            or not isinstance(payload[0], str)
            or not isinstance(payload[1], str)
            or not payload[1]
        ):
            raise ValueError("invalid audit cursor payload")
        occurred_at = datetime.fromisoformat(payload[0])
        AuditQueryService._validate_date_filter(occurred_at)
        return occurred_at, payload[1]

    @staticmethod
    def _validate_date_filter(value: datetime | None) -> None:
        if value is not None and value.utcoffset() is None:
            raise InvalidAuditQuery("audit date filters must include a timezone")
