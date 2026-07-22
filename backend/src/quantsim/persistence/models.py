from datetime import datetime
from pathlib import Path

from pydantic import BaseModel


class PersistenceStatus(BaseModel):
    database_path: Path
    schema_version: int
    writable: bool
    file_size: int
    last_backup_at: datetime | None = None
