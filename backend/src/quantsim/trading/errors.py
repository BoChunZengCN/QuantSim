class TradingError(Exception):
    code = "TRADING_ERROR"
    status_code = 409


class InvalidOrderTransition(TradingError):
    code = "INVALID_ORDER_TRANSITION"
