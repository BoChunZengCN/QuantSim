from quantsim.market_data.models import MarketEvent, QuoteEvent
from quantsim.trading.service import TradingService
from quantsim.portfolio.service import PortfolioService


class TradingCoordinator:
    def __init__(
        self, service: TradingService, portfolio: PortfolioService | None = None
    ) -> None:
        self.service = service
        self.portfolio = portfolio

    async def handle(self, event: MarketEvent) -> None:
        if isinstance(event, QuoteEvent):
            await self.service.process_quote(event)
            if self.portfolio is not None:
                self.portfolio.mark_to_market(event)
