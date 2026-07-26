from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
import json

from quantsim.market_data.models import QuoteEvent
from quantsim.market_data.simulator import SimulatorState
from quantsim.persistence.codec import dump_model
from quantsim.persistence.database import Database
from quantsim.persistence.errors import (
    PersistenceMigrationFailed,
)
from quantsim.persistence.models import (
    AuditEvent,
    CashLedgerEntry,
    MarketSnapshot,
    PositionLedgerEntry,
)
from quantsim.portfolio.models import DailyAccountSnapshot
from quantsim.routing.models import RoutingSnapshot
from quantsim.trading.models import (
    Account,
    Fill,
    Market,
    Order,
    OrderRecoveryStatus,
    OrderStatus,
    Position,
)
from quantsim.trading.policy_config import MarketPolicyConfig, TradingConfigAudit
from quantsim.trading.repository import InMemoryTradingRepository


class SqliteTradingRepository(InMemoryTradingRepository):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self._committed_lengths = {
            "fills": 0,
            "audit_events": 0,
            "cash_ledger": 0,
            "position_ledger": 0,
            "market_snapshots": 0,
            "policy_audits": 0,
        }
        self._committed_state: dict[str, dict[object, str]] = {}
        existed = self.database.path.exists()
        try:
            self.database.migrate()
        except PersistenceMigrationFailed:
            if not existed:
                raise
        except Exception as error:
            translated = PersistenceMigrationFailed(str(error))
            self.database.mark_degraded(translated)
            if not existed:
                raise translated from error
        self._load()

    @property
    def is_writable(self) -> bool:
        return self.database.write_available

    def _load(self) -> None:
        with self.database.connect() as connection:
            degraded = not self.is_writable
            schema: dict[str, set[str]] = {}
            if degraded:
                tables = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
                for table in tables:
                    name = table["name"]
                    escaped_name = name.replace('"', '""')
                    schema[name] = {
                        column["name"]
                        for column in connection.execute(
                            f'PRAGMA table_info("{escaped_name}")'
                        )
                    }

            def can_read(table: str, *columns: str) -> bool:
                return not degraded or set(columns) <= schema.get(table, set())

            if can_read("accounts", "payload"):
                for row in connection.execute("SELECT payload FROM accounts"):
                    account = Account.model_validate_json(row["payload"])
                    self.accounts[account.account_id] = account
            if can_read("positions", "payload"):
                for row in connection.execute("SELECT payload FROM positions"):
                    position = Position.model_validate_json(row["payload"])
                    key = (
                        position.account_id,
                        position.market.value,
                        position.symbol,
                    )
                    self.positions[key] = position
            recovery_updates: list[Order] = []
            if can_read("orders", "payload"):
                for row in connection.execute("SELECT payload FROM orders"):
                    order = Order.model_validate_json(row["payload"])
                    if order.status in {
                        OrderStatus.OPEN,
                        OrderStatus.PARTIALLY_FILLED,
                    }:
                        order = order.model_copy(
                            update={
                                "recovery_status": (
                                    OrderRecoveryStatus.RECOVERY_PENDING
                                )
                            }
                        )
                        recovery_updates.append(order)
                    self.orders[order.order_id] = order
                    self.request_ids[order.client_request_id] = order.order_id
            if can_read("fills", "payload", "created_at"):
                for row in connection.execute(
                    "SELECT payload FROM fills ORDER BY created_at"
                ):
                    self.fills.append(Fill.model_validate_json(row["payload"]))
            if can_read("latest_quotes", "payload"):
                for row in connection.execute("SELECT payload FROM latest_quotes"):
                    quote = QuoteEvent.model_validate_json(row["payload"])
                    self.quotes[(quote.market, quote.symbol)] = quote
            audit_columns = {
                "audit_id",
                "trace_id",
                "sequence",
                "event_type",
                "occurred_at",
                "actor_type",
                "actor_id",
                "account_id",
                "market",
                "symbol",
                "order_id",
                "result",
                "reason_code",
                "message",
                "before_state",
                "after_state",
                "metadata",
            }
            if can_read("audit_events", *audit_columns):
                for row in connection.execute(
                    "SELECT * FROM audit_events ORDER BY occurred_at, audit_id"
                ):
                    self.audit_events.append(self._audit_event(row))
            if can_read("cash_ledger", "payload", "occurred_at", "entry_id"):
                for row in connection.execute(
                    "SELECT payload FROM cash_ledger "
                    "ORDER BY occurred_at, entry_id"
                ):
                    self.cash_ledger.append(
                        CashLedgerEntry.model_validate_json(row["payload"])
                    )
            if can_read(
                "position_ledger",
                "payload",
                "occurred_at",
                "entry_id",
            ):
                for row in connection.execute(
                    "SELECT payload FROM position_ledger "
                    "ORDER BY occurred_at, entry_id"
                ):
                    self.position_ledger.append(
                        PositionLedgerEntry.model_validate_json(row["payload"])
                    )
            if can_read(
                "market_snapshots",
                "payload",
                "occurred_at",
                "snapshot_id",
            ):
                for row in connection.execute(
                    "SELECT payload FROM market_snapshots "
                    "ORDER BY occurred_at, snapshot_id"
                ):
                    self.market_snapshots.append(
                        MarketSnapshot.model_validate_json(row["payload"])
                    )
            if can_read("simulator_states", "payload"):
                for row in connection.execute(
                    "SELECT payload FROM simulator_states"
                ):
                    state = SimulatorState.model_validate_json(row["payload"])
                    self.simulator_states[state.source_id] = state
            if can_read("routing_states", "payload"):
                for row in connection.execute("SELECT payload FROM routing_states"):
                    snapshot = RoutingSnapshot.model_validate_json(row["payload"])
                    self.routing_snapshots[
                        (snapshot.market, snapshot.symbol)
                    ] = snapshot
            if can_read("daily_account_snapshots", "payload"):
                for row in connection.execute(
                    "SELECT payload FROM daily_account_snapshots"
                ):
                    snapshot = DailyAccountSnapshot.model_validate_json(
                        row["payload"]
                    )
                    key = (
                        snapshot.account_id,
                        snapshot.market_date.isoformat(),
                    )
                    self.daily_snapshots[key] = snapshot
            if can_read("policy_snapshots", "version", "market", "payload"):
                for row in connection.execute(
                    "SELECT version, market, payload FROM policy_snapshots "
                    "ORDER BY version, market"
                ):
                    self.policy_snapshots.setdefault(row["version"], {})[
                        Market(row["market"])
                    ] = MarketPolicyConfig.model_validate_json(row["payload"])
            if can_read("policy_config_audits", "version", "payload"):
                for row in connection.execute(
                    "SELECT payload FROM policy_config_audits ORDER BY version"
                ):
                    self.policy_audits.append(
                        TradingConfigAudit.model_validate_json(row["payload"])
                    )
        self._committed_state = self._state_payloads()
        for order in recovery_updates:
            self._committed_state["orders"].pop(order.order_id, None)
        self._committed_lengths = self._append_lengths()
        if recovery_updates and self.is_writable:
            self.flush()

    def query_audit_events(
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
        cursor: tuple[datetime, str] | None = None,
        limit: int,
    ) -> list[AuditEvent]:
        clauses: list[str] = []
        parameters: list[object] = []
        for column, value in (
            ("account_id", account_id),
            ("market", market.strip().upper() if market is not None else None),
            ("symbol", symbol.strip().upper() if symbol is not None else None),
            ("order_id", order_id),
            ("event_type", event_type),
            ("result", result),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                parameters.append(value)
        if start is not None:
            clauses.append("occurred_at >= ?")
            parameters.append(start.isoformat())
        if end is not None:
            clauses.append("occurred_at <= ?")
            parameters.append(end.isoformat())
        if cursor is not None:
            clauses.append("(occurred_at, audit_id) < (?, ?)")
            parameters.extend((cursor[0].isoformat(), cursor[1]))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        parameters.append(limit)
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM audit_events"
                f"{where} ORDER BY occurred_at DESC, audit_id DESC LIMIT ?",
                parameters,
            ).fetchall()
        return [self._audit_event(row) for row in rows]

    def get_trace(self, trace_id: str) -> list[AuditEvent]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM audit_events WHERE trace_id = ? "
                "ORDER BY sequence, audit_id",
                (trace_id,),
            ).fetchall()
        return [self._audit_event(row) for row in rows]

    def iter_cash_ledger(
        self, *, account_id: str | None = None, batch_size: int = 500
    ) -> Iterator[CashLedgerEntry]:
        cursor: tuple[str, str] | None = None
        while True:
            clauses: list[str] = []
            parameters: list[object] = []
            if account_id is not None:
                clauses.append("account_id = ?")
                parameters.append(account_id)
            if cursor is not None:
                clauses.append("(occurred_at, entry_id) > (?, ?)")
                parameters.extend(cursor)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            parameters.append(batch_size)
            with self.database.connect() as connection:
                rows = connection.execute(
                    "SELECT entry_id, occurred_at, payload FROM cash_ledger"
                    f"{where} ORDER BY occurred_at, entry_id LIMIT ?",
                    parameters,
                ).fetchall()
            if not rows:
                return
            for row in rows:
                yield CashLedgerEntry.model_validate_json(row["payload"])
            cursor = (rows[-1]["occurred_at"], rows[-1]["entry_id"])

    @staticmethod
    def _audit_event(row) -> AuditEvent:
        return AuditEvent(
            audit_id=row["audit_id"],
            trace_id=row["trace_id"],
            sequence=row["sequence"],
            event_type=row["event_type"],
            occurred_at=row["occurred_at"],
            actor_type=row["actor_type"],
            actor_id=row["actor_id"],
            account_id=row["account_id"],
            market=row["market"],
            symbol=row["symbol"],
            order_id=row["order_id"],
            result=row["result"],
            reason_code=row["reason_code"],
            message=row["message"],
            before_state=json.loads(row["before_state"])
            if row["before_state"]
            else None,
            after_state=json.loads(row["after_state"])
            if row["after_state"]
            else None,
            metadata=json.loads(row["metadata"]),
        )

    def flush(self) -> None:
        timestamp = datetime.now(UTC).isoformat()
        state_payloads = self._state_payloads()
        new_fills = self.fills[self._committed_lengths["fills"] :]
        new_audit_events = self.audit_events[
            self._committed_lengths["audit_events"] :
        ]
        new_cash_ledger = self.cash_ledger[
            self._committed_lengths["cash_ledger"] :
        ]
        new_position_ledger = self.position_ledger[
            self._committed_lengths["position_ledger"] :
        ]
        new_market_snapshots = self.market_snapshots[
            self._committed_lengths["market_snapshots"] :
        ]
        new_policy_audits = self.policy_audits[
            self._committed_lengths["policy_audits"] :
        ]
        with self.database.transaction() as connection:
            for account in self.accounts.values():
                payload = state_payloads["accounts"][account.account_id]
                if self._committed_state.get("accounts", {}).get(
                    account.account_id
                ) == payload:
                    continue
                connection.execute(
                    "INSERT INTO accounts(account_id, payload, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(account_id) DO UPDATE SET "
                    "payload=excluded.payload, updated_at=excluded.updated_at",
                    (account.account_id, payload, timestamp, timestamp),
                )
            for position in self.positions.values():
                key = (position.account_id, position.market.value, position.symbol)
                payload = state_payloads["positions"][key]
                if self._committed_state.get("positions", {}).get(key) == payload:
                    continue
                connection.execute(
                    "INSERT INTO positions(account_id, market, symbol, payload, updated_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(account_id, market, symbol) DO UPDATE SET "
                    "payload=excluded.payload, updated_at=excluded.updated_at",
                    (
                        position.account_id,
                        position.market.value,
                        position.symbol,
                        payload,
                        timestamp,
                    ),
                )
            for order in self.orders.values():
                payload = state_payloads["orders"][order.order_id]
                if self._committed_state.get("orders", {}).get(
                    order.order_id
                ) == payload:
                    continue
                connection.execute(
                    "INSERT INTO orders(" 
                    "order_id, client_request_id, account_id, market, symbol, status, "
                    "recovery_status, trace_id, payload, created_at, updated_at" 
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(order_id) DO UPDATE SET "
                    "status=excluded.status, recovery_status=excluded.recovery_status, "
                    "trace_id=excluded.trace_id, payload=excluded.payload, "
                    "updated_at=excluded.updated_at",
                    (
                        order.order_id,
                        order.client_request_id,
                        order.account_id,
                        order.market.value,
                        order.symbol,
                        order.status.value,
                        order.recovery_status.value,
                        order.trace_id or order.order_id,
                        payload,
                        order.created_at.isoformat(),
                        order.updated_at.isoformat(),
                    ),
                )
            for fill in new_fills:
                connection.execute(
                    "INSERT OR IGNORE INTO fills(" 
                    "fill_id, order_id, account_id, market, symbol, trace_id, payload, "
                    "created_at" 
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        fill.fill_id,
                        fill.order_id,
                        fill.account_id,
                        fill.market.value,
                        fill.symbol,
                        self.orders[fill.order_id].trace_id or fill.order_id,
                        dump_model(fill),
                        fill.created_at.isoformat(),
                    ),
                )
            for quote in self.quotes.values():
                key = (quote.market, quote.symbol)
                payload = state_payloads["quotes"][key]
                if self._committed_state.get("quotes", {}).get(key) == payload:
                    continue
                connection.execute(
                    "INSERT INTO latest_quotes(" 
                    "market, symbol, source_id, payload, event_time" 
                    ") VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(market, symbol) DO UPDATE SET "
                    "source_id=excluded.source_id, payload=excluded.payload, "
                    "event_time=excluded.event_time",
                    (
                        quote.market,
                        quote.symbol,
                        quote.source_id,
                        payload,
                        quote.received_timestamp.isoformat(),
                    ),
                )
            for event in new_audit_events:
                connection.execute(
                    "INSERT OR IGNORE INTO audit_events("
                    "audit_id, trace_id, sequence, event_type, occurred_at, actor_type, actor_id, "
                    "account_id, market, symbol, order_id, result, reason_code, message, "
                    "before_state, after_state, metadata"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        event.audit_id,
                        event.trace_id,
                        event.sequence,
                        event.event_type,
                        event.occurred_at.isoformat(),
                        event.actor_type.value,
                        event.actor_id,
                        event.account_id,
                        event.market,
                        event.symbol,
                        event.order_id,
                        event.result.value,
                        event.reason_code,
                        event.message,
                        json.dumps(event.before_state) if event.before_state else None,
                        json.dumps(event.after_state) if event.after_state else None,
                        json.dumps(event.metadata),
                    ),
                )
            for entry in new_cash_ledger:
                connection.execute(
                    "INSERT OR IGNORE INTO cash_ledger("
                    "entry_id, trace_id, account_id, order_id, entry_type, amount, "
                    "balance_after, payload, occurred_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        entry.entry_id,
                        entry.trace_id,
                        entry.account_id,
                        entry.order_id,
                        entry.entry_type,
                        str(entry.amount),
                        str(entry.balance_after),
                        dump_model(entry),
                        entry.occurred_at.isoformat(),
                    ),
                )
            for entry in new_position_ledger:
                connection.execute(
                    "INSERT OR IGNORE INTO position_ledger("
                    "entry_id, trace_id, account_id, market, symbol, order_id, "
                    "entry_type, quantity, quantity_after, payload, occurred_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        entry.entry_id,
                        entry.trace_id,
                        entry.account_id,
                        entry.market,
                        entry.symbol,
                        entry.order_id,
                        entry.entry_type,
                        str(entry.quantity),
                        str(entry.quantity_after),
                        dump_model(entry),
                        entry.occurred_at.isoformat(),
                    ),
                )
            for snapshot in new_market_snapshots:
                connection.execute(
                    "INSERT OR IGNORE INTO market_snapshots("
                    "snapshot_id, trace_id, account_id, order_id, market, symbol, "
                    "snapshot_type, payload, occurred_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        snapshot.snapshot_id,
                        snapshot.trace_id,
                        snapshot.account_id,
                        snapshot.order_id,
                        snapshot.market,
                        snapshot.symbol,
                        snapshot.snapshot_type,
                        dump_model(snapshot),
                        snapshot.occurred_at.isoformat(),
                    ),
                )
            for state in self.simulator_states.values():
                payload = state_payloads["simulator_states"][state.source_id]
                if self._committed_state.get("simulator_states", {}).get(
                    state.source_id
                ) == payload:
                    continue
                connection.execute(
                    "INSERT INTO simulator_states(source_id, payload, updated_at) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(source_id) DO UPDATE SET "
                    "payload=excluded.payload, updated_at=excluded.updated_at",
                    (state.source_id, payload, timestamp),
                )
            for snapshot in self.routing_snapshots.values():
                key = (snapshot.market, snapshot.symbol)
                payload = state_payloads["routing_snapshots"][key]
                if self._committed_state.get("routing_snapshots", {}).get(
                    key
                ) == payload:
                    continue
                connection.execute(
                    "INSERT INTO routing_states(market, symbol, payload, updated_at) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(market, symbol) DO UPDATE SET "
                    "payload=excluded.payload, updated_at=excluded.updated_at",
                    (
                        snapshot.market,
                        snapshot.symbol,
                        payload,
                        timestamp,
                    ),
                )
            for snapshot in self.daily_snapshots.values():
                key = (snapshot.account_id, snapshot.market_date.isoformat())
                payload = state_payloads["daily_snapshots"][key]
                if self._committed_state.get("daily_snapshots", {}).get(
                    key
                ) == payload:
                    continue
                connection.execute(
                    "INSERT INTO daily_account_snapshots("
                    "account_id, market_date, payload, valued_at"
                    ") VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(account_id, market_date) DO UPDATE SET "
                    "payload=excluded.payload, valued_at=excluded.valued_at",
                    (
                        snapshot.account_id,
                        snapshot.market_date.isoformat(),
                        payload,
                        snapshot.valued_at.isoformat(),
                    ),
                )
            for version, markets in self.policy_snapshots.items():
                for market, config in markets.items():
                    key = (version, market.value)
                    payload = state_payloads["policy_snapshots"][key]
                    if self._committed_state.get("policy_snapshots", {}).get(
                        key
                    ) == payload:
                        continue
                    connection.execute(
                        "INSERT OR IGNORE INTO policy_snapshots("
                        "version, market, payload, created_at"
                        ") VALUES (?, ?, ?, ?)",
                        (
                            version,
                            market.value,
                            payload,
                            timestamp,
                        ),
                    )
            for audit in new_policy_audits:
                connection.execute(
                    "INSERT OR IGNORE INTO policy_config_audits("
                    "version, market, actor_id, changed_at, payload"
                    ") VALUES (?, ?, ?, ?, ?)",
                    (
                        audit.version,
                        audit.market.value,
                        audit.actor_id,
                        audit.changed_at.isoformat(),
                        dump_model(audit),
                    ),
                )
        self._committed_state = state_payloads
        self._committed_lengths = self._append_lengths()

    def _append_lengths(self) -> dict[str, int]:
        return {
            "fills": len(self.fills),
            "audit_events": len(self.audit_events),
            "cash_ledger": len(self.cash_ledger),
            "position_ledger": len(self.position_ledger),
            "market_snapshots": len(self.market_snapshots),
            "policy_audits": len(self.policy_audits),
        }

    def _state_payloads(self) -> dict[str, dict[object, str]]:
        return {
            "accounts": {
                account.account_id: dump_model(account)
                for account in self.accounts.values()
            },
            "positions": {
                (
                    position.account_id,
                    position.market.value,
                    position.symbol,
                ): dump_model(position)
                for position in self.positions.values()
            },
            "orders": {
                order.order_id: dump_model(order)
                for order in self.orders.values()
            },
            "quotes": {
                (quote.market, quote.symbol): dump_model(quote)
                for quote in self.quotes.values()
            },
            "simulator_states": {
                state.source_id: dump_model(state)
                for state in self.simulator_states.values()
            },
            "routing_snapshots": {
                (snapshot.market, snapshot.symbol): dump_model(snapshot)
                for snapshot in self.routing_snapshots.values()
            },
            "daily_snapshots": {
                (
                    snapshot.account_id,
                    snapshot.market_date.isoformat(),
                ): dump_model(snapshot)
                for snapshot in self.daily_snapshots.values()
            },
            "policy_snapshots": {
                (version, market.value): dump_model(config)
                for version, markets in self.policy_snapshots.items()
                for market, config in markets.items()
            },
        }
