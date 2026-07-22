import asyncio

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

    def flush(self) -> None:
        """Persist current state when the repository has a durable backend."""
