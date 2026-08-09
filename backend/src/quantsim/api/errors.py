from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from quantsim.market_data.service import InvalidSourceTransition, SourceNotFound
from quantsim.persistence.errors import PersistenceError
from quantsim.trading.errors import OrderPolicyRejected, TradingError


def error_payload(code: str, message: str, request_id: str | None = None) -> dict[str, object]:
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id or str(uuid4()),
        }
    }


async def invalid_transition_handler(
    request: Request, error: InvalidSourceTransition
) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content=error_payload(
            "invalid_source_transition", str(error), getattr(request.state, "request_id", None)
        ),
    )


async def source_not_found_handler(request: Request, error: SourceNotFound) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content=error_payload(
            "source_not_found", str(error), getattr(request.state, "request_id", None)
        ),
    )


async def configuration_validation_handler(
    request: Request, error: ValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=error_payload(
            "invalid_configuration",
            str(error.errors()[0]["msg"]),
            getattr(request.state, "request_id", None),
        ),
    )


async def trading_error_handler(request: Request, error: TradingError) -> JSONResponse:
    payload = error_payload(
        error.code,
        str(error),
        getattr(request.state, "request_id", None),
    )
    if isinstance(error, OrderPolicyRejected):
        payload["error"]["checks"] = [
            item.model_dump(mode="json") for item in error.checks
        ]
    return JSONResponse(
        status_code=error.status_code,
        content=payload,
    )


async def persistence_error_handler(
    request: Request, error: PersistenceError
) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content=error_payload(
            error.code,
            str(error),
            getattr(request.state, "request_id", None),
        ),
    )
