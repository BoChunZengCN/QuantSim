from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class RejectReason(StrEnum):
    DUPLICATE = "duplicate"
    OUT_OF_ORDER = "out_of_order"
    INVALID_PAYLOAD = "invalid_payload"
    INVALID_TIMESTAMP = "invalid_timestamp"


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    accepted: bool
    reason: RejectReason | None = None


class QualitySnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    accepted: int = 0
    duplicates: int = 0
    out_of_order: int = 0
    invalid: int = 0
    latency_ms: int | None = None
