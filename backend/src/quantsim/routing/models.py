from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class RoutingState(StrEnum):
    UNASSIGNED = "unassigned"
    ACTIVE = "active"
    DEGRADED = "degraded"
    SWITCHING = "switching"
    SUSPENDED = "suspended"


class RoutingSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    market: str
    symbol: str
    state: RoutingState
    primary_source_id: str | None = None
    candidates: tuple[str, ...] = ()
    auto_switch_enabled: bool = True
    cooldown_until: datetime | None = None
    last_reason: str | None = None


class SwitchRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    market: str
    symbol: str
    previous_source_id: str | None
    new_source_id: str | None
    reason: str
    previous_score: Decimal | None
    new_score: Decimal | None
    elapsed_ms: int
    config_version: int
    switched_at: datetime
