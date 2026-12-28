"""Tests for spoilage risk prediction."""

from app.core.intelligence.spoilage import SpoilagePredictor
from app.core.simulation.thermal import CompressorState, DoorState, ThermalModel

import pytest


@pytest.fixture()
def predictor():
    return SpoilagePredictor(thermal_model=ThermalModel())


def test_in_range_history_is_low_risk(predictor):
    risk = predictor.predict_risk(
        temperature_history=[4.0, 4.1, 3.9, 4.0, 4.05],
        cargo_type="vaccine",
        time_in_transit=600,
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,  # avoid freeze artifact
    )
    assert risk.level in ("low", "medium")
    assert 0.0 <= risk.probability <= 1.0
    assert risk.reason


def test_out_of_range_current_is_critical(predictor):
    risk = predictor.predict_risk(
        temperature_history=[4.0, 6.0, 9.0, 12.0],
        cargo_type="vaccine",
        time_in_transit=1800,
        ambient_temp=35.0,
        compressor_state=CompressorState.FAILED,
    )
    assert risk.level == "critical"
    assert risk.probability == 1.0
    assert "outside" in risk.reason.lower()


def test_freeze_excursion_is_critical(predictor):
    risk = predictor.predict_risk(
        temperature_history=[4.0, 3.0, 1.5, -0.5],
        cargo_type="vaccine",  # freeze threshold 0.0
        time_in_transit=1200,
        ambient_temp=32.0,
        compressor_state=CompressorState.WORKING,
    )
    assert risk.level == "critical"
    assert risk.probability == 1.0
    assert "freeze" in risk.reason.lower()


def test_excursion_budget_consumed_raises_level(predictor):
    """Most of the excursion budget spent → at least medium/high."""
    history = [4.0] * 5 + [10.0] * 20  # long excursion at the end
    timestamps = [float(i * 300) for i in range(len(history))]  # 300 s apart
    risk = predictor.predict_risk(
        temperature_history=history,
        cargo_type="vaccine",
        time_in_transit=300 * (len(history) - 1),
        ambient_temp=35.0,
        compressor_state=CompressorState.FAILED,
        timestamps=timestamps,
    )
    # 20 samples × 300 s = 6000 s outside band vs 3600 s budget → >100%.
    assert risk.excursion_seconds >= 3600
    assert risk.level in ("high", "critical")


def test_temperature_trend_classification(predictor):
    rising = predictor.predict_risk(
        temperature_history=[2.5, 3.0, 3.5, 4.0, 4.5],
        cargo_type="vaccine",
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
    )
    assert rising.temperature_trend == "rising"

    falling = predictor.predict_risk(
        temperature_history=[5.5, 5.0, 4.5, 4.0, 3.5],
        cargo_type="vaccine",
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
    )
    assert falling.temperature_trend == "falling"

    stable = predictor.predict_risk(
        temperature_history=[4.0, 4.0, 4.0, 4.0, 4.0],
        cargo_type="vaccine",
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
    )
    assert stable.temperature_trend == "stable"


def test_empty_history_is_low_with_unknown_reason(predictor):
    risk = predictor.predict_risk(
        temperature_history=[],
        cargo_type="vaccine",
    )
    assert risk.level == "low"
    assert "unknown" in risk.reason.lower() or "no temperature history" in risk.reason.lower()


def test_trajectory_risk_critical_when_already_outside(predictor):
    risk = predictor.predict_trajectory_risk(
        current_temp=12.0,
        ambient_temp=35.0,
        compressor_working=False,
        cargo_type="vaccine",
    )
    assert risk.level == "critical"
    assert risk.probability == 1.0


def test_trajectory_risk_high_when_warming_out_of_band(predictor):
    """Failed compressor in hot ambient: 1h projection leaves the band."""
    risk = predictor.predict_trajectory_risk(
        current_temp=4.0,
        ambient_temp=35.0,
        compressor_working=False,
        cargo_type="vaccine",
    )
    assert risk.level in ("high", "medium")
    assert risk.predicted_temp_1hr is not None
    assert risk.predicted_temp_1hr > 8.0
    assert risk.temperature_trend == "rising"


def test_trajectory_risk_low_in_mild_conditions(predictor):
    """Mild ambient + failed compressor keeps cargo in band for >2h."""
    risk = predictor.predict_trajectory_risk(
        current_temp=4.0,
        ambient_temp=6.0,
        compressor_working=False,
        cargo_type="vaccine",
    )
    assert risk.level == "low"
    assert risk.predicted_temp_1hr is not None
    assert 2.0 <= risk.predicted_temp_1hr <= 8.0


def test_trajectory_risk_is_deterministic(predictor):
    kwargs = dict(
        current_temp=4.0,
        ambient_temp=35.0,
        compressor_working=False,
        cargo_type="vaccine",
    )
    first = predictor.predict_trajectory_risk(**kwargs)
    second = predictor.predict_trajectory_risk(**kwargs)
    assert first == second


def test_spoilage_risk_has_all_documented_fields(predictor):
    risk = predictor.predict_risk(
        temperature_history=[4.0, 4.2],
        cargo_type="vaccine",
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
    )
    for field_name in (
        "level",
        "probability",
        "holdover_remaining",
        "reason",
        "predicted_temp_1hr",
        "temperature_trend",
    ):
        assert hasattr(risk, field_name), f"missing field {field_name}"