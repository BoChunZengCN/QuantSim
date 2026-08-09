from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    version: int
    sql: str


MIGRATIONS = (
    Migration(
        version=1,
        sql="""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS accounts (
            account_id TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS positions (
            account_id TEXT NOT NULL,
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            payload TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (account_id, market, symbol),
            FOREIGN KEY (account_id) REFERENCES accounts(account_id)
        );

        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            client_request_id TEXT NOT NULL UNIQUE,
            account_id TEXT NOT NULL,
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            status TEXT NOT NULL,
            recovery_status TEXT NOT NULL DEFAULT 'ACTIVE',
            trace_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id)
        );

        CREATE TABLE IF NOT EXISTS fills (
            fill_id TEXT PRIMARY KEY,
            order_id TEXT NOT NULL,
            account_id TEXT NOT NULL,
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(order_id),
            FOREIGN KEY (account_id) REFERENCES accounts(account_id)
        );

        CREATE TABLE IF NOT EXISTS cash_ledger (
            entry_id TEXT PRIMARY KEY,
            trace_id TEXT NOT NULL,
            account_id TEXT NOT NULL,
            order_id TEXT,
            entry_type TEXT NOT NULL,
            amount TEXT NOT NULL,
            balance_after TEXT NOT NULL,
            payload TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id)
        );

        CREATE TABLE IF NOT EXISTS position_ledger (
            entry_id TEXT PRIMARY KEY,
            trace_id TEXT NOT NULL,
            account_id TEXT NOT NULL,
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            order_id TEXT,
            entry_type TEXT NOT NULL,
            quantity TEXT NOT NULL,
            quantity_after TEXT NOT NULL,
            payload TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            FOREIGN KEY (account_id) REFERENCES accounts(account_id)
        );

        CREATE TABLE IF NOT EXISTS latest_quotes (
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            source_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            event_time TEXT NOT NULL,
            PRIMARY KEY (market, symbol)
        );

        CREATE TABLE IF NOT EXISTS simulator_states (
            source_id TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS market_snapshots (
            snapshot_id TEXT PRIMARY KEY,
            trace_id TEXT NOT NULL,
            account_id TEXT,
            order_id TEXT,
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            snapshot_type TEXT NOT NULL,
            payload TEXT NOT NULL,
            occurred_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_events (
            audit_id TEXT PRIMARY KEY,
            trace_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            actor_type TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            account_id TEXT,
            market TEXT,
            symbol TEXT,
            order_id TEXT,
            result TEXT NOT NULL,
            reason_code TEXT,
            message TEXT NOT NULL,
            before_state TEXT,
            after_state TEXT,
            metadata TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS daily_account_snapshots (
            account_id TEXT NOT NULL,
            market_date TEXT NOT NULL,
            payload TEXT NOT NULL,
            valued_at TEXT NOT NULL,
            PRIMARY KEY (account_id, market_date),
            FOREIGN KEY (account_id) REFERENCES accounts(account_id)
        );

        CREATE TABLE IF NOT EXISTS policy_snapshots (
            version INTEGER NOT NULL,
            market TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (version, market)
        );

        CREATE INDEX IF NOT EXISTS idx_orders_account_created
            ON orders(account_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_orders_symbol_created
            ON orders(market, symbol, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_fills_account_created
            ON fills(account_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_cash_ledger_account_time
            ON cash_ledger(account_id, occurred_at DESC);
        CREATE INDEX IF NOT EXISTS idx_position_ledger_account_symbol_time
            ON position_ledger(account_id, market, symbol, occurred_at DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_time
            ON audit_events(occurred_at DESC, audit_id DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_trace
            ON audit_events(trace_id, sequence);
        CREATE INDEX IF NOT EXISTS idx_audit_filters
            ON audit_events(account_id, market, symbol, event_type, result);
        """,
    ),
    Migration(
        version=2,
        sql="""
        CREATE INDEX IF NOT EXISTS idx_cash_ledger_cursor
            ON cash_ledger(occurred_at, entry_id);
        CREATE INDEX IF NOT EXISTS idx_cash_ledger_account_cursor
            ON cash_ledger(account_id, occurred_at, entry_id);
        """,
    ),
    Migration(
        version=3,
        sql="""
        CREATE TABLE IF NOT EXISTS routing_states (
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            payload TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (market, symbol)
        );
        """,
    ),
    Migration(
        version=4,
        sql="""
        CREATE TABLE IF NOT EXISTS policy_config_audits (
            version INTEGER PRIMARY KEY,
            market TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            changed_at TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        """,
    ),
)

LATEST_SCHEMA_VERSION = MIGRATIONS[-1].version
