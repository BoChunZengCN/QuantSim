class TradingError(Exception):
    code = "TRADING_ERROR"
    status_code = 409


class InvalidOrderTransition(TradingError):
    code = "INVALID_ORDER_TRANSITION"


class AccountNotFound(TradingError):
    code = "ACCOUNT_NOT_FOUND"
    status_code = 404


class AccountAlreadyExists(TradingError):
    code = "ACCOUNT_ALREADY_EXISTS"


class AccountMarketMismatch(TradingError):
    code = "ACCOUNT_MARKET_MISMATCH"


class InsufficientCash(TradingError):
    code = "INSUFFICIENT_CASH"


class InsufficientPosition(TradingError):
    code = "INSUFFICIENT_POSITION"


class QuoteUnavailable(TradingError):
    code = "QUOTE_UNAVAILABLE"


class OrderNotFound(TradingError):
    code = "ORDER_NOT_FOUND"
    status_code = 404


class OrderNotCancellable(TradingError):
    code = "ORDER_NOT_CANCELLABLE"


class DuplicateRequest(TradingError):
    code = "DUPLICATE_REQUEST"


class OrderPolicyRejected(TradingError):
    code = "ORDER_POLICY_REJECTED"
    status_code = 422

    def __init__(self, checks: list[object]) -> None:
        self.checks = checks
        super().__init__("order rejected by trading policy")
