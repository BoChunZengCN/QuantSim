import json

from pydantic import TypeAdapter

from quantsim.market_data.models import MarketEvent

_market_event_adapter = TypeAdapter(MarketEvent)


def encode_event(event: MarketEvent) -> bytes:
    envelope = {
        "version": 1,
        "type": "market_event",
        "data": event.model_dump(mode="json"),
    }
    return json.dumps(envelope, separators=(",", ":")).encode()


def decode_event(payload: bytes) -> MarketEvent:
    envelope = json.loads(payload)
    if envelope.get("version") != 1 or envelope.get("type") != "market_event":
        raise ValueError("unsupported market-event envelope")
    return _market_event_adapter.validate_python(envelope["data"])
