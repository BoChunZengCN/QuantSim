import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from quantsim.api.dependencies import ApplicationServices
from quantsim.market_data.models import MarketEvent

router = APIRouter()


@router.websocket("/ws/events")
async def events(websocket: WebSocket) -> None:
    await websocket.accept()
    services: ApplicationServices = websocket.app.state.services
    queue: asyncio.Queue[tuple[str, MarketEvent]] = asyncio.Queue(maxsize=1000)

    def receive(event: MarketEvent) -> None:
        if not queue.full():
            queue.put_nowait(("market_event", event))

    def receive_selected(event: MarketEvent) -> None:
        if not queue.full():
            queue.put_nowait(("selected_market_event", event))

    services.bus.subscribe(receive)
    services.selected_bus.subscribe(receive_selected)
    try:
        while True:
            event_type, event = await queue.get()
            await websocket.send_json(
                {
                    "type": event_type,
                    "version": 1,
                    "data": event.model_dump(mode="json"),
                }
            )
    except WebSocketDisconnect:
        return
