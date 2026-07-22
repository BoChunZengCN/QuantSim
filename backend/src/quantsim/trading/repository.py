import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

from quantsim.persistence.models import AuditEvent, CashLedgerEntry, PositionLedgerEntry
from quantsim.market_data.simulator import SimulatorState
from quantsim.portfolio.models import DailyAccountSnapshot
from quantsim.trading.models import Account, Fill, LedgerEntry, Order, Position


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
        self.simulator_states: dict[str, SimulatorState] = {}
        self.daily_snapshots: dict[tuple[str, str], DailyAccountSnapshot] = {}

    def flush(self) -> None:
        """Persist current state when the repository has a durable backend."""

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
            "simulator_states": dict(self.simulator_states),
            "daily_snapshots": dict(self.daily_snapshots),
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

    def save_simulator_state(self, state: SimulatorState) -> None:
        self.simulator_states[state.source_id] = state
        self.flush()

    def list_simulator_states(self) -> list[SimulatorState]:
        return list(self.simulator_states.values())

    def save_daily_snapshot(self, snapshot: DailyAccountSnapshot) -> None:
        self.daily_snapshots[(snapshot.account_id, snapshot.market_date.isoformat())] = (
            snapshot
        )
        self.flush()
