from datetime import date

from fastapi import APIRouter, Depends

from quantsim.api.dependencies import ApplicationServices
from quantsim.api.router import services
from quantsim.portfolio.models import (
    DailyAccountSnapshot,
    PortfolioSummary,
    ValuedPosition,
)

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@router.get("/summary")
def portfolio_summary(
    account_id: str, app: ApplicationServices = Depends(services)
) -> PortfolioSummary:
    return app.portfolio.summary(account_id)


@router.get("/positions")
def portfolio_positions(
    account_id: str, app: ApplicationServices = Depends(services)
) -> list[ValuedPosition]:
    return app.portfolio.positions(account_id)


@router.get("/daily-snapshots")
def portfolio_daily_snapshots(
    account_id: str,
    start: date | None = None,
    end: date | None = None,
    app: ApplicationServices = Depends(services),
) -> list[DailyAccountSnapshot]:
    return [
        item
        for item in app.portfolio.daily_snapshots(account_id)
        if (start is None or item.market_date >= start)
        and (end is None or item.market_date <= end)
    ]
