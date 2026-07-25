from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantsim.trading.models import Market
from quantsim.trading.policy_config import TradingPolicyRegistry
from quantsim.trading.repository import InMemoryTradingRepository
from quantsim.trading.service import TradingService


def test_registry_has_distinct_cn_and_us_simulation_defaults() -> None:
    registry = TradingPolicyRegistry()

    cn = registry.effective(Market.CN)
    us = registry.effective(Market.US)

    assert registry.version == 1
    assert cn.commission_rate == Decimal("0.0003")
    assert cn.stamp_duty_rate == Decimal("0.0005")
    assert cn.buy_lot_size == Decimal("100")
    assert us.commission_per_share == Decimal("0.005")
    assert us.t_plus_one is False


def test_market_override_increments_version_and_preserves_snapshot() -> None:
    registry = TradingPolicyRegistry()
    original = registry.snapshot(1, Market.CN)

    audit = registry.update_market(Market.CN, {"slippage_bps": "5"})

    assert registry.version == 2
    assert audit.version == 2
    assert original.slippage_bps == Decimal("2")
    assert registry.snapshot(1, Market.CN).slippage_bps == Decimal("2")
    assert registry.effective(Market.CN).slippage_bps == Decimal("5")


def test_rejects_incompatible_exposure_and_cash_buffer() -> None:
    registry = TradingPolicyRegistry()

    with pytest.raises(ValidationError):
        registry.update_market(
            Market.US,
            {
                "max_total_position_percent": "95",
                "min_cash_buffer_percent": "10",
            },
        )

    assert registry.version == 1


def test_policy_registry_rolls_back_when_repository_commit_fails() -> None:
    class FailingFlushRepository(InMemoryTradingRepository):
        fail_flush = False

        def flush(self) -> None:
            if self.fail_flush:
                raise RuntimeError("forced policy persistence failure")

    repository = FailingFlushRepository()
    trading = TradingService(repository)
    repository.fail_flush = True

    with pytest.raises(RuntimeError, match="forced policy persistence failure"):
        trading.update_policy(Market.US, {"slippage_bps": "100"})

    assert trading.policies.version == 1
    assert trading.policies.effective(Market.US).slippage_bps == Decimal("2")
    assert max(repository.policy_snapshots) == 1
