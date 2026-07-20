from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantsim.trading.models import Market
from quantsim.trading.policy_config import TradingPolicyRegistry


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
