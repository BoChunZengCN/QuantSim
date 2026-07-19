from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class QualityWeights(BaseModel):
    model_config = ConfigDict(frozen=True)

    availability: int = Field(default=35, ge=0, le=100)
    latency: int = Field(default=25, ge=0, le=100)
    completeness: int = Field(default=20, ge=0, le=100)
    accuracy: int = Field(default=20, ge=0, le=100)

    @model_validator(mode="after")
    def require_total_of_100(self) -> "QualityWeights":
        if sum(self.model_dump().values()) != 100:
            raise ValueError("quality weights must sum to 100")
        return self


class QualityConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    window_seconds: int = Field(default=300, gt=0)
    refresh_seconds: int = Field(default=10, gt=0)
    heartbeat_failures: int = Field(default=3, gt=0)
    no_data_timeout_seconds: int = Field(default=10, gt=0)
    latency_good_ms: int = Field(default=100, ge=0)
    latency_bad_ms: int = Field(default=1000, gt=0)
    degraded_score: int = Field(default=60, ge=0, le=100)
    recovery_score: int = Field(default=70, ge=0, le=100)
    low_score_periods: int = Field(default=3, gt=0)
    price_deviation_limit_percent: float = Field(default=5, gt=0, le=100)
    cooldown_seconds: int = Field(default=30, gt=0)
    weights: QualityWeights = Field(default_factory=QualityWeights)

    @model_validator(mode="after")
    def require_recovery_above_degraded(self) -> "QualityConfig":
        if self.recovery_score <= self.degraded_score:
            raise ValueError("recovery_score must be greater than degraded_score")
        return self

    @model_validator(mode="after")
    def require_latency_range(self) -> "QualityConfig":
        if self.latency_bad_ms <= self.latency_good_ms:
            raise ValueError("latency_bad_ms must be greater than latency_good_ms")
        return self


class ConfigAudit(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: int
    scope: str
    before: dict[str, Any]
    after: dict[str, Any]
    changed_at: datetime


class ConfigRegistry:
    def __init__(self, global_config: QualityConfig | None = None) -> None:
        self._global = global_config or QualityConfig()
        self._overrides: dict[str, dict[str, Any]] = {}
        self._version = 1
        self._audits: list[ConfigAudit] = []

    @property
    def version(self) -> int:
        return self._version

    @property
    def global_config(self) -> QualityConfig:
        return self._global

    @property
    def audits(self) -> tuple[ConfigAudit, ...]:
        return tuple(self._audits)

    def effective(self, source_id: str) -> QualityConfig:
        return QualityConfig.model_validate(
            self._global.model_copy(update=self._overrides.get(source_id, {})).model_dump()
        )

    def update_global(self, changes: dict[str, Any]) -> ConfigAudit:
        before = self._global.model_dump()
        after_model = QualityConfig.model_validate({**before, **changes})
        self._global = after_model
        return self._record("global", before, after_model.model_dump())

    def set_override(self, source_id: str, changes: dict[str, Any]) -> ConfigAudit:
        before = self.effective(source_id).model_dump()
        proposed = {**self._overrides.get(source_id, {}), **changes}
        after = QualityConfig.model_validate({**self._global.model_dump(), **proposed})
        self._overrides[source_id] = proposed
        return self._record(f"source:{source_id}", before, after.model_dump())

    def clear_override(self, source_id: str) -> ConfigAudit:
        before = self.effective(source_id).model_dump()
        self._overrides.pop(source_id, None)
        after = self.effective(source_id).model_dump()
        return self._record(f"source:{source_id}", before, after)

    def override(self, source_id: str) -> dict[str, Any]:
        return dict(self._overrides.get(source_id, {}))

    def _record(
        self, scope: str, before: dict[str, Any], after: dict[str, Any]
    ) -> ConfigAudit:
        self._version += 1
        audit = ConfigAudit(
            version=self._version,
            scope=scope,
            before=before,
            after=after,
            changed_at=datetime.now(UTC),
        )
        self._audits.append(audit)
        return audit
