from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel


class PersistenceStatus(BaseModel):
    database_path: Path
    schema_version: int
    writable: bool
    file_size: int
    last_backup_at: datetime | None = None
    error_code: str | None = None


class AuditActorType(StrEnum):
    USER = "USER"
    SYSTEM = "SYSTEM"
    STRATEGY = "STRATEGY"


class AuditResult(StrEnum):
    SUCCESS = "SUCCESS"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class AuditEvent(BaseModel):
    audit_id: str
    trace_id: str
    sequence: int
    event_type: str
    occurred_at: datetime
    actor_type: AuditActorType = AuditActorType.SYSTEM
    actor_id: str = "local-system"
    account_id: str | None = None
    market: str | None = None
    symbol: str | None = None
    order_id: str | None = None
    result: AuditResult = AuditResult.SUCCESS
    reason_code: str | None = None
    message: str
    before_state: dict[str, object] | None = None
    after_state: dict[str, object] | None = None
    metadata: dict[str, object] = {}


class CashLedgerEntry(BaseModel):
    entry_id: str
    trace_id: str
    account_id: str
    order_id: str | None = None
    entry_type: str
    amount: Decimal
    balance_after: Decimal
    occurred_at: datetime
    metadata: dict[str, object] = {}


class PositionLedgerEntry(BaseModel):
    entry_id: str
    trace_id: str
    account_id: str
    market: str
    symbol: str
    order_id: str | None = None
    entry_type: str
    quantity: Decimal
    quantity_after: Decimal
    occurred_at: datetime
    metadata: dict[str, object] = {}


class MarketSnapshot(BaseModel):
    snapshot_id: str
    trace_id: str
    account_id: str | None = None
    order_id: str | None = None
    market: str
    symbol: str
    snapshot_type: str
    payload: dict[str, object]
    occurred_at: datetime
