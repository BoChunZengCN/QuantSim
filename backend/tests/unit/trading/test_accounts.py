from decimal import Decimal

from quantsim.trading.models import Currency, Market
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService


def service() -> TradingService:
    return TradingService(InMemoryTradingRepository())


def test_bootstrap_creates_usd_and_cny_accounts() -> None:
    accounts = service().list_accounts()

    assert {(item.market, item.currency) for item in accounts} == {
        (Market.US, Currency.USD),
        (Market.CN, Currency.CNY),
    }
    assert {item.account_id for item in accounts} == {"paper-usd", "paper-cny"}


def test_accounts_keep_balances_isolated() -> None:
    trading = service()
    usd = trading.get_account("paper-usd")
    cny = trading.get_account("paper-cny")

    assert usd.cash_balance == Decimal("100000.00")
    assert cny.cash_balance == Decimal("100000.00")
    assert usd.available_cash == usd.cash_balance
    assert cny.available_cash == cny.cash_balance


def test_creates_additional_account_with_matching_currency() -> None:
    created = service().create_account(
        account_id="cn-second",
        name="第二个人民币账户",
        market=Market.CN,
        currency=Currency.CNY,
        initial_cash=Decimal("50000"),
    )

    assert created.currency is Currency.CNY
    assert created.cash_balance == Decimal("50000")
