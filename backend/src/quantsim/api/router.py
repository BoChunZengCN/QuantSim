from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status

from quantsim.api.dependencies import ApplicationServices
from quantsim.api.schemas import (
    AutoSwitchUpdate,
    BenchmarkSelection,
    InjectionCreate,
    SourceCreate,
    SourceSelection,
    SubscriptionCreate,
)
from quantsim.market_data.service import SourceSnapshot
from quantsim.market_data.simulator import SourceConfig

router = APIRouter(prefix="/api")


def services(request: Request) -> ApplicationServices:
    return request.app.state.services


@router.get("/sources")
async def list_sources(
    app: ApplicationServices = Depends(services),
) -> list[SourceSnapshot]:
    return await app.sources.list()


@router.post("/sources", status_code=status.HTTP_201_CREATED)
async def create_source(
    body: SourceCreate, app: ApplicationServices = Depends(services)
) -> SourceSnapshot:
    return await app.sources.create(SourceConfig(**body.model_dump(), symbols=[]))


@router.post("/sources/{source_id}/subscriptions")
async def add_subscription(
    source_id: str,
    body: SubscriptionCreate,
    app: ApplicationServices = Depends(services),
) -> SourceSnapshot:
    return await app.sources.add_subscription(source_id, body.symbol)


@router.delete("/sources/{source_id}/subscriptions/{symbol}")
async def remove_subscription(
    source_id: str, symbol: str, app: ApplicationServices = Depends(services)
) -> SourceSnapshot:
    return await app.sources.remove_subscription(source_id, symbol)


@router.post("/sources/{source_id}/actions/{action}")
async def source_action(
    source_id: str, action: str, app: ApplicationServices = Depends(services)
) -> SourceSnapshot:
    handlers = {
        "start": app.sources.start,
        "pause": app.sources.pause,
        "resume": app.sources.resume,
        "stop": app.sources.stop,
    }
    if action not in handlers:
        raise HTTPException(status_code=404, detail="unknown source action")
    return await handlers[action](source_id)


@router.post("/sources/{source_id}/injections")
async def inject_anomaly(
    source_id: str,
    body: InjectionCreate,
    app: ApplicationServices = Depends(services),
) -> SourceSnapshot:
    return await app.sources.inject(source_id, body.type)


@router.get("/market/latest")
async def latest_market_event(
    market: str, symbol: str, app: ApplicationServices = Depends(services)
) -> object:
    event = await app.hot.latest(market, symbol)
    if event is None:
        raise HTTPException(status_code=404, detail="market event not found")
    return event


@router.get("/market/history")
async def market_history(
    market: str, symbol: str, app: ApplicationServices = Depends(services)
) -> list[object]:
    return await app.history.query(market, symbol)


@router.get("/quality")
async def quality(app: ApplicationServices = Depends(services)) -> object:
    return app.validator.snapshot()


@router.get("/comparison/{market}/{symbol}")
async def comparison(
    market: str, symbol: str, app: ApplicationServices = Depends(services)
) -> object:
    snapshot = app.comparison.snapshot(market, symbol)
    return {
        **snapshot.comparison.model_dump(mode="json"),
        "scores": {
            source_id: score.model_dump(mode="json")
            for source_id, score in snapshot.scores.items()
        },
        "routing": snapshot.routing.model_dump(mode="json"),
    }


@router.put("/comparison/{market}/{symbol}/benchmark")
async def set_benchmark(
    market: str,
    symbol: str,
    body: BenchmarkSelection,
    app: ApplicationServices = Depends(services),
) -> dict[str, str | None]:
    return {"source_id": app.comparison.set_benchmark(market, symbol, body.source_id)}


@router.delete("/comparison/{market}/{symbol}/benchmark")
async def clear_benchmark(
    market: str, symbol: str, app: ApplicationServices = Depends(services)
) -> dict[str, str | None]:
    return {"source_id": app.comparison.set_benchmark(market, symbol, None)}


@router.get("/routing")
async def list_routes(app: ApplicationServices = Depends(services)) -> list[object]:
    return app.routing.list()


@router.get("/routing-switches")
async def routing_switches(app: ApplicationServices = Depends(services)) -> list[object]:
    return app.routing.switches


@router.get("/routing/{market}/{symbol}")
async def route(
    market: str, symbol: str, app: ApplicationServices = Depends(services)
) -> object:
    return app.routing.get(market, symbol)


@router.put("/routing/{market}/{symbol}/primary")
async def assign_primary(
    market: str,
    symbol: str,
    body: SourceSelection,
    app: ApplicationServices = Depends(services),
) -> object:
    return await app.routing.assign(market, symbol, body.source_id)


@router.put("/routing/{market}/{symbol}/auto-switch")
async def update_auto_switch(
    market: str,
    symbol: str,
    body: AutoSwitchUpdate,
    app: ApplicationServices = Depends(services),
) -> object:
    return await app.routing.set_auto_switch(market, symbol, body.enabled)


@router.post("/routing/{market}/{symbol}/switch")
async def manual_switch(
    market: str,
    symbol: str,
    body: SourceSelection,
    app: ApplicationServices = Depends(services),
) -> object:
    current = app.comparison.snapshot(market, symbol)
    return await app.routing.manual_switch(
        market,
        symbol,
        body.source_id,
        current.scores,
        confirm_unhealthy=body.confirm_unhealthy,
        config_version=app.configs.version,
        now=datetime.now(UTC),
    )


@router.get("/quality/config")
async def quality_config(app: ApplicationServices = Depends(services)) -> object:
    return {
        "version": app.configs.version,
        "global": app.configs.global_config,
    }


@router.patch("/quality/config/global")
async def update_global_quality_config(
    body: dict[str, Any] = Body(...),
    app: ApplicationServices = Depends(services),
) -> object:
    return app.configs.update_global(body)


@router.get("/quality/config/sources/{source_id}")
async def source_quality_config(
    source_id: str, app: ApplicationServices = Depends(services)
) -> object:
    return {
        "override": app.configs.override(source_id),
        "effective": app.configs.effective(source_id),
    }


@router.put("/quality/config/sources/{source_id}")
async def update_source_quality_config(
    source_id: str,
    body: dict[str, Any] = Body(...),
    app: ApplicationServices = Depends(services),
) -> object:
    audit = app.configs.set_override(source_id, body)
    return {
        "audit": audit,
        "override": app.configs.override(source_id),
        "effective": app.configs.effective(source_id),
    }


@router.delete("/quality/config/sources/{source_id}")
async def clear_source_quality_config(
    source_id: str, app: ApplicationServices = Depends(services)
) -> object:
    audit = app.configs.clear_override(source_id)
    return {
        "audit": audit,
        "override": {},
        "effective": app.configs.effective(source_id),
    }
