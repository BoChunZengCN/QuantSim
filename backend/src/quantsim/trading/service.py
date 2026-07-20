from decimal import Decimal

from quantsim.trading.errors import AccountMarketMismatch, AccountNotFound
from quantsim.trading.models import Account, Currency, Market
from quantsim.trading.repository import InMemoryTradingRepository


class TradingService:
    def __init__(self, repository: InMemoryTradingRepository) -> None:
        self.repository = repository
        self._bootstrap()

    def _bootstrap(self) -> None:
        if self.repository.accounts:
            return
        self.create_account(
            account_id="paper-usd",
            name="美股模拟账户",
            market=Market.US,
            currency=Currency.USD,
            initial_cash=Decimal("100000.00"),
        )
        self.create_account(
            account_id="paper-cny",
            name="A股模拟账户",
            market=Market.CN,
            currency=Currency.CNY,
            initial_cash=Decimal("100000.00"),
        )

    def create_account(
        self,
        *,
        account_id: str,
        name: str,
        market: Market,
        currency: Currency,
        initial_cash: Decimal,
    ) -> Account:
        expected = Currency.USD if market is Market.US else Currency.CNY
        if currency is not expected:
            raise AccountMarketMismatch(f"{market} accounts require {expected}")
        account = Account(
            account_id=account_id,
            name=name,
            market=market,
            currency=currency,
            cash_balance=initial_cash,
        )
        self.repository.accounts[account_id] = account
        return account

    def list_accounts(self) -> list[Account]:
        return list(self.repository.accounts.values())

    def get_account(self, account_id: str) -> Account:
        try:
            return self.repository.accounts[account_id]
        except KeyError as error:
            raise AccountNotFound(account_id) from error
