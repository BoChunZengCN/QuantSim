from __future__ import annotations

from datetime import UTC, datetime
import json

from quantsim.market_data.models import QuoteEvent
from quantsim.market_data.simulator import SimulatorState
from quantsim.persistence.codec import dump_model
from quantsim.persistence.database import Database
from quantsim.persistence.models import AuditEvent, CashLedgerEntry, PositionLedgerEntry
from quantsim.portfolio.models import DailyAccountSnapshot
from quantsim.trading.models import (
    Account,
    Fill,
    Order,
    OrderRecoveryStatus,
    OrderStatus,
    Position,
)
from quantsim.trading.repository import InMemoryTradingRepository


class SqliteTradingRepository(InMemoryTradingRepository):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.database = database
        self.database.migrate()
        self._load()

    def _load(self) -> None:
        with self.database.connect() as connection:
            for row in connection.execute("SELECT payload FROM accounts"):
                account = Account.model_validate_json(row["payload"])
                self.accounts[account.account_id] = account
            for row in connection.execute("SELECT payload FROM positions"):
                position = Position.model_validate_json(row["payload"])
                key = (position.account_id, position.market.value, position.symbol)
                self.positions[key] = position
            recovery_updates: list[Order] = []
            for row in connection.execute("SELECT payload FROM orders"):
                order = Order.model_validate_json(row["payload"])
                if order.status in {OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED}:
                    order = order.model_copy(
                        update={"recovery_status": OrderRecoveryStatus.RECOVERY_PENDING}
                    )
                    recovery_updates.append(order)
                self.orders[order.order_id] = order
                self.request_ids[order.client_request_id] = order.order_id
            for row in connection.execute("SELECT payload FROM fills ORDER BY created_at"):
                self.fills.append(Fill.model_validate_json(row["payload"]))
            for row in connection.execute("SELECT payload FROM latest_quotes"):
                quote = QuoteEvent.model_validate_json(row["payload"])
                self.quotes[(quote.market, quote.symbol)] = quote
            for row in connection.execute(
                "SELECT * FROM audit_events ORDER BY occurred_at, audit_id"
            ):
                self.audit_events.append(
                    AuditEvent(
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
                )
            for row in connection.execute(
                "SELECT payload FROM cash_ledger ORDER BY occurred_at, entry_id"
            ):
                self.cash_ledger.append(CashLedgerEntry.model_validate_json(row["payload"]))
            for row in connection.execute(
                "SELECT payload FROM position_ledger ORDER BY occurred_at, entry_id"
            ):
                self.position_ledger.append(
                    PositionLedgerEntry.model_validate_json(row["payload"])
                )
            for row in connection.execute("SELECT payload FROM simulator_states"):
                state = SimulatorState.model_validate_json(row["payload"])
                self.simulator_states[state.source_id] = state
            for row in connection.execute("SELECT payload FROM daily_account_snapshots"):
                snapshot = DailyAccountSnapshot.model_validate_json(row["payload"])
                key = (snapshot.account_id, snapshot.market_date.isoformat())
                self.daily_snapshots[key] = snapshot
        if recovery_updates:
            self.flush()

    def flush(self) -> None:
        timestamp = datetime.now(UTC).isoformat()
        with self.database.transaction() as connection:
            for account in self.accounts.values():
                connection.execute(
                    "INSERT INTO accounts(account_id, payload, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(account_id) DO UPDATE SET "
                    "payload=excluded.payload, updated_at=excluded.updated_at",
                    (account.account_id, dump_model(account), timestamp, timestamp),
                )
            for position in self.positions.values():
                connection.execute(
                    "INSERT INTO positions(account_id, market, symbol, payload, updated_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(account_id, market, symbol) DO UPDATE SET "
                    "payload=excluded.payload, updated_at=excluded.updated_at",
                    (
                        position.account_id,
                        position.market.value,
                        position.symbol,
                        dump_model(position),
                        timestamp,
                    ),
                )
            for order in self.orders.values():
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
                        dump_model(order),
                        order.created_at.isoformat(),
                        order.updated_at.isoformat(),
                    ),
                )
            for fill in self.fills:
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
                        dump_model(quote),
                        quote.received_timestamp.isoformat(),
                    ),
                )
            for event in self.audit_events:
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
            for entry in self.cash_ledger:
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
            for entry in self.position_ledger:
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
            for state in self.simulator_states.values():
                connection.execute(
                    "INSERT INTO simulator_states(source_id, payload, updated_at) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(source_id) DO UPDATE SET "
                    "payload=excluded.payload, updated_at=excluded.updated_at",
                    (state.source_id, dump_model(state), timestamp),
                )
            for snapshot in self.daily_snapshots.values():
                connection.execute(
                    "INSERT INTO daily_account_snapshots("
                    "account_id, market_date, payload, valued_at"
                    ") VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(account_id, market_date) DO UPDATE SET "
                    "payload=excluded.payload, valued_at=excluded.valued_at",
                    (
                        snapshot.account_id,
                        snapshot.market_date.isoformat(),
                        dump_model(snapshot),
                        snapshot.valued_at.isoformat(),
                    ),
                )
