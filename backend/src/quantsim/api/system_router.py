from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict

from quantsim.api.dependencies import ApplicationServices
from quantsim.api.router import services
from quantsim.persistence.models import AuditActorType, AuditEvent, AuditResult
from quantsim.trading.models import OrderRecoveryStatus

router = APIRouter(prefix="/api/system", tags=["system"])


class BackupResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: Path
    size: int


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
    target = database.backup()
    trace_id = request.state.request_id
    sequence = 1 + sum(
        item.trace_id == trace_id for item in app.trading.repository.audit_events
    )
    app.trading.repository.audit_events.append(
        AuditEvent(
            audit_id=target.stem,
            trace_id=trace_id,
            sequence=sequence,
            event_type="DATABASE_BACKUP_CREATED",
            occurred_at=database.status().last_backup_at,
            actor_type=AuditActorType.USER,
            actor_id="local-user",
            result=AuditResult.SUCCESS,
            message="local SQLite backup created",
            metadata={"path": str(target), "size": target.stat().st_size},
        )
    )
    app.trading.repository.flush()
    return BackupResult(path=target, size=target.stat().st_size)
