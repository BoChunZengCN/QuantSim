class TradingError(Exception):
    code = "TRADING_ERROR"
    status_code = 409


class InvalidOrderTransition(TradingError):
    code = "INVALID_ORDER_TRANSITION"


class AccountNotFound(TradingError):
    code = "ACCOUNT_NOT_FOUND"
    status_code = 404


class AccountMarketMismatch(TradingError):
    code = "ACCOUNT_MARKET_MISMATCH"
