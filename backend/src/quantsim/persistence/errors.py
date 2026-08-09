class PersistenceError(Exception):
    code = "PERSISTENCE_ERROR"
    status_code = 503


class PersistenceBusy(PersistenceError):
    code = "PERSISTENCE_BUSY"


class PersistenceReadOnly(PersistenceError):
    code = "PERSISTENCE_READ_ONLY"


class PersistenceMigrationFailed(PersistenceError):
    code = "PERSISTENCE_MIGRATION_FAILED"


class PersistenceBackupFailed(PersistenceError):
    code = "PERSISTENCE_BACKUP_FAILED"


class InvalidAuditQuery(PersistenceError):
    code = "INVALID_AUDIT_QUERY"
    status_code = 422
