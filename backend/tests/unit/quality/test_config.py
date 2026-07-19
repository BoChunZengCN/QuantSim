import pytest
from pydantic import ValidationError

from quantsim.quality.config import ConfigRegistry, QualityConfig, QualityWeights


def test_default_configuration_matches_approved_thresholds() -> None:
    config = QualityConfig()

    assert config.window_seconds == 300
    assert config.refresh_seconds == 10
    assert config.degraded_score == 60
    assert config.recovery_score == 70
    assert config.weights.model_dump() == {
        "availability": 35,
        "latency": 25,
        "completeness": 20,
        "accuracy": 20,
    }


def test_source_override_inherits_unspecified_global_values() -> None:
    registry = ConfigRegistry()

    audit = registry.set_override("sim-1", {"no_data_timeout_seconds": 20})
    effective = registry.effective("sim-1")

    assert effective.no_data_timeout_seconds == 20
    assert effective.window_seconds == 300
    assert audit.version == 2
    assert audit.scope == "source:sim-1"


def test_global_update_is_visible_through_source_override() -> None:
    registry = ConfigRegistry()
    registry.set_override("sim-1", {"no_data_timeout_seconds": 20})

    registry.update_global({"window_seconds": 600})

    assert registry.effective("sim-1").window_seconds == 600


def test_clear_override_returns_source_to_global_configuration() -> None:
    registry = ConfigRegistry()
    registry.set_override("sim-1", {"no_data_timeout_seconds": 20})

    registry.clear_override("sim-1")

    assert registry.effective("sim-1").no_data_timeout_seconds == 10


def test_weights_must_sum_to_100() -> None:
    with pytest.raises(ValidationError, match="100"):
        QualityWeights(availability=40, latency=25, completeness=20, accuracy=20)


def test_recovery_score_must_exceed_degraded_score() -> None:
    with pytest.raises(ValidationError, match="recovery_score"):
        QualityConfig(degraded_score=70, recovery_score=60)
