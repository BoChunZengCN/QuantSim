from quantsim.market_data.models import MarketEvent, QuoteEvent
from quantsim.trading.service import TradingService


class TradingCoordinator:
    def __init__(self, service: TradingService) -> None:
        self.service = service

    async def handle(self, event: MarketEvent) -> None:
        if isinstance(event, QuoteEvent):
            await self.service.process_quote(event)
