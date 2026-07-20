from fastapi import APIRouter, Depends, status

from quantsim.api.dependencies import ApplicationServices
from quantsim.api.router import services
from quantsim.api.trading_schemas import TradingAccountCreate
from quantsim.trading.models import Market, SubmitOrder

router = APIRouter(prefix="/api/trading", tags=["trading"])


@router.post("/accounts", status_code=status.HTTP_201_CREATED)
async def create_account(
    body: TradingAccountCreate,
    app: ApplicationServices = Depends(services),
) -> object:
    return app.trading.create_account(**body.model_dump())


@router.get("/accounts")
async def list_accounts(
    app: ApplicationServices = Depends(services),
) -> list[object]:
    return app.trading.list_accounts()


@router.get("/accounts/{account_id}")
async def get_account(
    account_id: str,
    app: ApplicationServices = Depends(services),
) -> object:
    return app.trading.get_account(account_id)


@router.post("/orders", status_code=status.HTTP_201_CREATED)
async def submit_order(
    body: SubmitOrder,
    app: ApplicationServices = Depends(services),
) -> object:
    return await app.trading.submit_order(body)


@router.post("/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    app: ApplicationServices = Depends(services),
) -> object:
    return await app.trading.cancel_order(order_id)


@router.get("/orders")
async def list_orders(
    account_id: str | None = None,
    market: Market | None = None,
    symbol: str | None = None,
    app: ApplicationServices = Depends(services),
) -> list[object]:
    items = app.trading.list_orders()
    return [
        item
        for item in items
        if (account_id is None or item.account_id == account_id)
        and (market is None or item.market is market)
        and (symbol is None or item.symbol == symbol.strip().upper())
    ]


@router.get("/fills")
async def list_fills(
    account_id: str | None = None,
    app: ApplicationServices = Depends(services),
) -> list[object]:
    return [
        item
        for item in app.trading.list_fills()
        if account_id is None or item.account_id == account_id
    ]


@router.get("/positions")
async def list_positions(
    account_id: str | None = None,
    app: ApplicationServices = Depends(services),
) -> list[object]:
    return [
        item
        for item in app.trading.list_positions()
        if account_id is None or item.account_id == account_id
    ]


@router.get("/quotes/{market}/{symbol}")
async def latest_trading_quote(
    market: Market,
    symbol: str,
    app: ApplicationServices = Depends(services),
) -> object:
    return app.trading.get_quote(market, symbol)
