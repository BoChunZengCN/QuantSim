from quantsim.market_data.models import MarketEvent, QuoteEvent


class ClickHouseHistory:
    def __init__(self, client: object) -> None:
        self._client = client

    async def append(self, event: MarketEvent) -> None:
        payload = event.model_dump(mode="json")
        row = [
            payload["event_id"],
            payload["event_type"],
            payload["source_id"],
            payload["market"],
            payload["symbol"],
            payload["source_timestamp"],
            payload["received_timestamp"],
            payload["sequence"],
            payload.get("bid_price"),
            payload.get("bid_size"),
            payload.get("ask_price"),
            payload.get("ask_size"),
            payload.get("price"),
            payload.get("quantity"),
            payload["schema_version"],
        ]
        await self._client.insert(
            "market_events",
            [row],
            column_names=[
                "event_id",
                "event_type",
                "source_id",
                "market",
                "symbol",
                "source_timestamp",
                "received_timestamp",
                "sequence",
                "bid_price",
                "bid_size",
                "ask_price",
                "ask_size",
                "trade_price",
                "trade_quantity",
                "schema_version",
            ],
        )

    async def query(self, market: str, symbol: str) -> list[MarketEvent]:
        result = await self._client.query(
            """
            SELECT event_id, source_id, market, symbol, source_timestamp,
                   received_timestamp, sequence, bid_price, bid_size,
                   ask_price, ask_size, schema_version
            FROM market_events
            WHERE market = %(market)s AND symbol = %(symbol)s AND event_type = 'quote'
            ORDER BY source_timestamp
            LIMIT 1000
            """,
            parameters={"market": market.upper(), "symbol": symbol.upper()},
        )
        return [
            QuoteEvent(
                event_id=row[0],
                source_id=row[1],
                market=row[2],
                symbol=row[3],
                source_timestamp=row[4],
                received_timestamp=row[5],
                sequence=row[6],
                bid_price=row[7],
                bid_size=row[8],
                ask_price=row[9],
                ask_size=row[10],
                schema_version=row[11],
            )
            for row in result.result_rows
        ]
