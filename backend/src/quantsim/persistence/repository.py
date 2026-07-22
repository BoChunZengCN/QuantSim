from __future__ import annotations

from datetime import UTC, datetime

from quantsim.market_data.models import QuoteEvent
from quantsim.persistence.codec import dump_model
from quantsim.persistence.database import Database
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
