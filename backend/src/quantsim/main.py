from uuid import uuid4

from fastapi import FastAPI
from fastapi import Request
from pydantic import ValidationError

from quantsim.api.dependencies import ApplicationServices, build_services
from quantsim.api.errors import (
    configuration_validation_handler,
    invalid_transition_handler,
    persistence_error_handler,
    source_not_found_handler,
    trading_error_handler,
)
from quantsim.api.router import router as api_router
from quantsim.api.portfolio_router import router as portfolio_router
from quantsim.api.audit_router import router as audit_router
from quantsim.api.export_router import router as export_router
from quantsim.api.system_router import router as system_router
from quantsim.api.trading_router import router as trading_router
from quantsim.api.websocket import router as websocket_router
from quantsim.market_data.service import InvalidSourceTransition, SourceNotFound
from quantsim.persistence.errors import PersistenceError
from quantsim.shared.config import Settings, get_settings
from quantsim.trading.errors import TradingError


def create_services(
    settings: Settings | None = None, *, persistent: bool = False
) -> ApplicationServices:
    return build_services(settings, persistent=persistent)


def create_app(
    settings: Settings | None = None,
    *,
    services: ApplicationServices | None = None,
) -> FastAPI:
    active_settings = settings or get_settings()
    app = FastAPI(title="QuantSim API", version="0.1.0")
    app.state.services = services or create_services(active_settings)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id", str(uuid4()))
        response = await call_next(request)
        response.headers["x-request-id"] = request.state.request_id
        return response

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": active_settings.app_name}

    app.add_exception_handler(InvalidSourceTransition, invalid_transition_handler)
    app.add_exception_handler(SourceNotFound, source_not_found_handler)
    app.add_exception_handler(ValidationError, configuration_validation_handler)
    app.add_exception_handler(TradingError, trading_error_handler)
    app.add_exception_handler(PersistenceError, persistence_error_handler)
    app.include_router(api_router)
    app.include_router(portfolio_router)
    app.include_router(audit_router)
    app.include_router(export_router)
    app.include_router(system_router)
    app.include_router(trading_router)
    app.include_router(websocket_router)
    return app


def create_production_app() -> FastAPI:
    settings = get_settings()
    return create_app(
        settings,
        services=create_services(settings, persistent=True),
    )


app = create_app()
