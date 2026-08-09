import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from time import perf_counter

from quantsim.market_data.models import MarketEvent
from quantsim.quality.config import QualityConfig
from quantsim.quality.scoring import QualityScore, QualityState
from quantsim.routing.models import RoutingSnapshot, RoutingState, SwitchRecord


@dataclass
class _Route:
    market: str
    symbol: str
    state: RoutingState = RoutingState.UNASSIGNED
    primary: str | None = None
    candidates: tuple[str, ...] = ()
    auto_switch_enabled: bool = True
    cooldown_until: datetime | None = None
    last_reason: str | None = None
    low_score_periods: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def snapshot(self) -> RoutingSnapshot:
        return RoutingSnapshot(
            market=self.market,
            symbol=self.symbol,
            state=self.state,
            primary_source_id=self.primary,
            candidates=self.candidates,
            auto_switch_enabled=self.auto_switch_enabled,
            cooldown_until=self.cooldown_until,
            last_reason=self.last_reason,
        )


class RoutingService:
    def __init__(
        self,
        *,
        restored_routes: list[RoutingSnapshot] | None = None,
        state_handler: Callable[[RoutingSnapshot], None] | None = None,
    ) -> None:
        self._routes: dict[tuple[str, str], _Route] = {}
        self.switches: list[SwitchRecord] = []
        self._state_handler = state_handler
        for snapshot in restored_routes or []:
            key = (snapshot.market.upper(), snapshot.symbol.upper())
            self._routes[key] = _Route(
                market=key[0],
                symbol=key[1],
                state=snapshot.state,
                primary=snapshot.primary_source_id,
                candidates=snapshot.candidates,
                auto_switch_enabled=snapshot.auto_switch_enabled,
                cooldown_until=snapshot.cooldown_until,
                last_reason=snapshot.last_reason,
            )

    async def assign(self, market: str, symbol: str, source_id: str) -> RoutingSnapshot:
        route_existed = self._key(market, symbol) in self._routes
        route = self._route(market, symbol)
        async with route.lock:
            checkpoint = self._checkpoint(route, route_existed=route_existed)
            try:
                route.primary = source_id
                route.state = RoutingState.ACTIVE
                route.last_reason = "manual_assignment"
                snapshot = route.snapshot()
                self._persist(snapshot)
                return snapshot
            except Exception:
                self._rollback(route, checkpoint)
                raise

    async def manual_switch(
        self,
        market: str,
        symbol: str,
        source_id: str,
        scores: dict[str, QualityScore],
        *,
        confirm_unhealthy: bool = False,
        config_version: int = 1,
        now: datetime,
    ) -> RoutingSnapshot:
        target = scores.get(source_id)
        if target is None:
            raise ValueError("target source has no quality score")
        if target.state is not QualityState.HEALTHY and not confirm_unhealthy:
            raise ValueError("manual switch to unhealthy source requires confirmation")
        route_existed = self._key(market, symbol) in self._routes
        route = self._route(market, symbol)
        async with route.lock:
            return self._switch(
                route,
                source_id,
                "manual_switch",
                scores,
                config_version,
                now,
                0,
                rollback=self._checkpoint(route, route_existed=route_existed),
            )

    async def set_auto_switch(
        self, market: str, symbol: str, enabled: bool
    ) -> RoutingSnapshot:
        route_existed = self._key(market, symbol) in self._routes
        route = self._route(market, symbol)
        async with route.lock:
            checkpoint = self._checkpoint(route, route_existed=route_existed)
            try:
                route.auto_switch_enabled = enabled
                snapshot = route.snapshot()
                self._persist(snapshot)
                return snapshot
            except Exception:
                self._rollback(route, checkpoint)
                raise

    async def evaluate(
        self,
        market: str,
        symbol: str,
        scores: dict[str, QualityScore],
        config: QualityConfig,
        *,
        config_version: int,
        now: datetime,
    ) -> RoutingSnapshot:
        route_existed = self._key(market, symbol) in self._routes
        route = self._route(market, symbol)
        async with route.lock:
            checkpoint = self._checkpoint(route, route_existed=route_existed)
            route.candidates = tuple(
                score.source_id
                for score in sorted(
                    scores.values(),
                    key=lambda item: (-item.total, item.p95_latency_ms, item.source_id),
                )
                if score.state is QualityState.HEALTHY
                and score.total >= config.recovery_score
                and item_source(item=score) != route.primary
            )
            if not route.auto_switch_enabled or route.primary is None:
                return route.snapshot()

            primary = scores.get(route.primary)
            reason: str | None = None
            if primary is None or primary.state is QualityState.OFFLINE:
                reason = "primary_offline"
            elif (
                primary.deviation_percent is not None
                and primary.deviation_percent
                > config.price_deviation_limit_percent
            ):
                reason = "price_deviation"
            elif primary.total < config.degraded_score:
                route.low_score_periods += 1
                route.state = RoutingState.DEGRADED
                if route.low_score_periods >= config.low_score_periods:
                    reason = "quality_score"
            else:
                route.low_score_periods = 0
                route.state = RoutingState.ACTIVE

            if reason is None:
                return route.snapshot()
            if (
                route.cooldown_until is not None
                and now < route.cooldown_until
                and reason != "primary_offline"
            ):
                return route.snapshot()

            started = perf_counter()
            backup = self._best_backup(route.primary, scores, config)
            elapsed_ms = round((perf_counter() - started) * 1000)
            if backup is None:
                return self._switch(
                    route,
                    None,
                    "no_healthy_backup",
                    scores,
                    config_version,
                    now,
                    elapsed_ms,
                    rollback=checkpoint,
                )
            return self._switch(
                route, backup.source_id, reason, scores, config_version, now, elapsed_ms,
                cooldown_seconds=config.cooldown_seconds,
                rollback=checkpoint,
            )

    def selected(self, event: MarketEvent) -> MarketEvent | None:
        route = self._routes.get((event.market, event.symbol))
        if (
            route is None
            or route.state is RoutingState.SUSPENDED
            or route.primary != event.source_id
        ):
            return None
        return event

    def get(self, market: str, symbol: str) -> RoutingSnapshot:
        return self._route(market, symbol).snapshot()

    def list(self) -> list[RoutingSnapshot]:
        return [route.snapshot() for route in self._routes.values()]

    @staticmethod
    def _best_backup(
        primary: str,
        scores: dict[str, QualityScore],
        config: QualityConfig,
    ) -> QualityScore | None:
        candidates = [
            score
            for source_id, score in scores.items()
            if source_id != primary
            and score.state is QualityState.HEALTHY
            and score.total >= config.recovery_score
            and (
                score.deviation_percent is None
                or score.deviation_percent <= config.price_deviation_limit_percent
            )
        ]
        return min(
            candidates,
            key=lambda item: (-item.total, item.p95_latency_ms, item.source_id),
            default=None,
        )

    def _switch(
        self,
        route: _Route,
        target: str | None,
        reason: str,
        scores: dict[str, QualityScore],
        config_version: int,
        now: datetime,
        elapsed_ms: int,
        *,
        cooldown_seconds: int | None = None,
        rollback: tuple[RoutingSnapshot, int, int, bool] | None = None,
    ) -> RoutingSnapshot:
        checkpoint = rollback or self._checkpoint(route)
        previous = route.primary
        if previous == target:
            return route.snapshot()
        previous_score = scores.get(previous) if previous else None
        new_score = scores.get(target) if target else None
        route.primary = target
        route.state = RoutingState.ACTIVE if target else RoutingState.SUSPENDED
        route.last_reason = reason
        route.low_score_periods = 0
        route.cooldown_until = (
            now + timedelta(seconds=cooldown_seconds) if cooldown_seconds else None
        )
        self.switches.append(
            SwitchRecord(
                market=route.market,
                symbol=route.symbol,
                previous_source_id=previous,
                new_source_id=target,
                reason=reason,
                previous_score=previous_score.total if previous_score else None,
                new_score=new_score.total if new_score else None,
                elapsed_ms=elapsed_ms,
                config_version=config_version,
                switched_at=now,
            )
        )
        snapshot = route.snapshot()
        try:
            self._persist(snapshot)
            return snapshot
        except Exception:
            self._rollback(route, checkpoint)
            raise

    def _route(self, market: str, symbol: str) -> _Route:
        key = self._key(market, symbol)
        if key not in self._routes:
            self._routes[key] = _Route(market=key[0], symbol=key[1])
        return self._routes[key]

    @staticmethod
    def _key(market: str, symbol: str) -> tuple[str, str]:
        return market.upper(), symbol.upper()

    def _persist(self, snapshot: RoutingSnapshot) -> None:
        if self._state_handler is not None:
            self._state_handler(snapshot)

    def _checkpoint(
        self,
        route: _Route,
        *,
        route_existed: bool = True,
    ) -> tuple[RoutingSnapshot, int, int, bool]:
        return (
            route.snapshot(),
            route.low_score_periods,
            len(self.switches),
            route_existed,
        )

    def _rollback(
        self,
        route: _Route,
        checkpoint: tuple[RoutingSnapshot, int, int, bool],
    ) -> None:
        snapshot, low_score_periods, switch_count, route_existed = checkpoint
        route.state = snapshot.state
        route.primary = snapshot.primary_source_id
        route.candidates = snapshot.candidates
        route.auto_switch_enabled = snapshot.auto_switch_enabled
        route.cooldown_until = snapshot.cooldown_until
        route.last_reason = snapshot.last_reason
        route.low_score_periods = low_score_periods
        del self.switches[switch_count:]
        if not route_existed:
            self._routes.pop((route.market, route.symbol), None)


def item_source(item: QualityScore) -> str:
    return item.source_id
