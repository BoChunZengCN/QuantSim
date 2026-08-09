from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict

from quantsim.api.dependencies import ApplicationServices
from quantsim.api.router import services
from quantsim.persistence.errors import PersistenceBackupFailed
from quantsim.persistence.models import AuditActorType, AuditEvent, AuditResult
from quantsim.trading.models import OrderRecoveryStatus

router = APIRouter(prefix="/api/system", tags=["system"])


class BackupResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: Path
    size: int
    audit_persisted: bool = True
    warning_code: str | None = None


def _database(app: ApplicationServices):
    if app.database is None:
        raise HTTPException(status_code=503, detail="persistent database is disabled")
    return app.database


@router.get("/persistence")
def persistence_status(app: ApplicationServices = Depends(services)) -> dict[str, object]:
    database = _database(app)
    current = database.status().model_dump(mode="json")
    current["pending_recovery_orders"] = sum(
        item.recovery_status is OrderRecoveryStatus.RECOVERY_PENDING
        for item in app.trading.list_orders()
    )
    return current


@router.post("/backup", status_code=status.HTTP_201_CREATED)
def create_backup(
    request: Request, app: ApplicationServices = Depends(services)
) -> BackupResult:
    database = _database(app)
    trace_id = request.state.request_id
    try:
        target = database.backup()
    except Exception as error:
        try:
            with app.trading.repository.atomic():
                _append_backup_audit(
                    app,
                    trace_id=trace_id,
                    event_type="DATABASE_BACKUP_FAILED",
                    result=AuditResult.FAILED,
                    reason_code="PERSISTENCE_BACKUP_FAILED",
                    message="local SQLite backup failed",
                    metadata={"error": str(error)},
                )
        except Exception:
            pass
        raise PersistenceBackupFailed("local SQLite backup failed") from error

    size = target.stat().st_size
    try:
        with app.trading.repository.atomic():
            _append_backup_audit(
                app,
                trace_id=trace_id,
                event_type="DATABASE_BACKUP_CREATED",
                result=AuditResult.SUCCESS,
                message="local SQLite backup created",
                metadata={"path": str(target), "size": size},
            )
    except Exception:
        return BackupResult(
            path=target,
            size=size,
            audit_persisted=False,
            warning_code="BACKUP_AUDIT_FAILED",
        )
    return BackupResult(path=target, size=size)


def _append_backup_audit(
    app: ApplicationServices,
    *,
    trace_id: str,
    event_type: str,
    result: AuditResult,
    message: str,
    metadata: dict[str, object],
    reason_code: str | None = None,
) -> None:
    sequence = 1 + sum(
        item.trace_id == trace_id for item in app.trading.repository.audit_events
    )
    app.trading.repository.audit_events.append(
        AuditEvent(
            audit_id=str(uuid4()),
            trace_id=trace_id,
            sequence=sequence,
            event_type=event_type,
            occurred_at=datetime.now(UTC),
            actor_type=AuditActorType.USER,
            actor_id="local-user",
            result=result,
            reason_code=reason_code,
            message=message,
            metadata=metadata,
        )
    )
