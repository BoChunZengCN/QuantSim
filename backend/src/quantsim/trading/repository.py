import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime

from quantsim.persistence.models import (
    AuditEvent,
    CashLedgerEntry,
    MarketSnapshot,
    PositionLedgerEntry,
)
from quantsim.market_data.simulator import SimulatorState
from quantsim.portfolio.models import DailyAccountSnapshot
from quantsim.routing.models import RoutingSnapshot
from quantsim.trading.models import Account, Fill, LedgerEntry, Market, Order, Position
from quantsim.trading.policy_config import MarketPolicyConfig, TradingConfigAudit


class InMemoryTradingRepository:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.accounts: dict[str, Account] = {}
        self.orders: dict[str, Order] = {}
        self.fills: list[Fill] = []
        self.positions: dict[tuple[str, str, str], Position] = {}
        self.ledger: list[LedgerEntry] = []
        self.quotes: dict[tuple[str, str], object] = {}
        self.request_ids: dict[str, str] = {}
        self.rollover_results: dict[str, list[Position]] = {}
        self.rejections: list[object] = []
        self.audit_events: list[AuditEvent] = []
        self.cash_ledger: list[CashLedgerEntry] = []
        self.position_ledger: list[PositionLedgerEntry] = []
        self.market_snapshots: list[MarketSnapshot] = []
        self.simulator_states: dict[str, SimulatorState] = {}
        self.daily_snapshots: dict[tuple[str, str], DailyAccountSnapshot] = {}
        self.policy_snapshots: dict[int, dict[Market, MarketPolicyConfig]] = {}
        self.policy_audits: list[TradingConfigAudit] = []
        self.routing_snapshots: dict[tuple[str, str], RoutingSnapshot] = {}

    def flush(self) -> None:
        """Persist current state when the repository has a durable backend."""

    @property
    def is_writable(self) -> bool:
        return True

    @contextmanager
    def atomic(
        self, *, commit_on: tuple[type[Exception], ...] = ()
    ) -> Iterator[None]:
        snapshot = {
            "accounts": dict(self.accounts),
            "orders": dict(self.orders),
            "fills": list(self.fills),
            "positions": dict(self.positions),
            "ledger": list(self.ledger),
            "quotes": dict(self.quotes),
            "request_ids": dict(self.request_ids),
            "rollover_results": dict(self.rollover_results),
            "rejections": list(self.rejections),
            "audit_events": list(self.audit_events),
            "cash_ledger": list(self.cash_ledger),
            "position_ledger": list(self.position_ledger),
            "market_snapshots": list(self.market_snapshots),
            "simulator_states": dict(self.simulator_states),
            "daily_snapshots": dict(self.daily_snapshots),
            "policy_snapshots": deepcopy(self.policy_snapshots),
            "policy_audits": list(self.policy_audits),
            "routing_snapshots": dict(self.routing_snapshots),
        }
        try:
            yield
            self.flush()
        except commit_on:
            self.flush()
            raise
        except Exception:
            for name, value in snapshot.items():
                setattr(self, name, value)
            raise

    def get_trace(self, trace_id: str) -> list[AuditEvent]:
        return sorted(
            (item for item in self.audit_events if item.trace_id == trace_id),
            key=lambda item: item.sequence,
        )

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
        items = sorted(
            self.audit_events,
            key=lambda item: (item.occurred_at, item.audit_id),
            reverse=True,
        )
        return [
            item
            for item in items
            if (account_id is None or item.account_id == account_id)
            and (market is None or item.market == market.strip().upper())
            and (symbol is None or item.symbol == symbol.strip().upper())
            and (order_id is None or item.order_id == order_id)
            and (event_type is None or item.event_type == event_type)
            and (result is None or item.result.value == result)
            and (start is None or item.occurred_at >= start)
            and (end is None or item.occurred_at <= end)
            and (
                cursor is None
                or (item.occurred_at, item.audit_id) < cursor
            )
        ][:limit]

    def iter_cash_ledger(
        self, *, account_id: str | None = None, batch_size: int = 500
    ) -> Iterator[CashLedgerEntry]:
        del batch_size
        yield from (
            item
            for item in self.cash_ledger
            if account_id is None or item.account_id == account_id
        )

    def save_simulator_state(self, state: SimulatorState) -> None:
        self.simulator_states[state.source_id] = state
        self.flush()

    def list_simulator_states(self) -> list[SimulatorState]:
        return list(self.simulator_states.values())

    def save_routing_snapshot(self, snapshot: RoutingSnapshot) -> None:
        key = (snapshot.market, snapshot.symbol)
        previous = self.routing_snapshots.get(key)
        self.routing_snapshots[key] = snapshot
        try:
            self.flush()
        except Exception:
            if previous is None:
                self.routing_snapshots.pop(key, None)
            else:
                self.routing_snapshots[key] = previous
            raise

    def list_routing_snapshots(self) -> list[RoutingSnapshot]:
        return list(self.routing_snapshots.values())

    def save_daily_snapshot(self, snapshot: DailyAccountSnapshot) -> None:
        self.daily_snapshots[(snapshot.account_id, snapshot.market_date.isoformat())] = (
            snapshot
        )
        self.flush()
