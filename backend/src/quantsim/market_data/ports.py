from collections.abc import AsyncIterator
from typing import Protocol

from quantsim.market_data.models import MarketEvent


class DataSourceAdapter(Protocol):
    def events(self) -> AsyncIterator[MarketEvent]: ...
