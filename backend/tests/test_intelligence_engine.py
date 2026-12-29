
"""Tests for the POLARIS central intelligence engine."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.intelligence.engine import POLARISIntelligenceEngine
from app.core.intelligence.equipment import EquipmentHealthMonitor
from app.core.simulation.thermal import ThermalModel
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment

BASE_TIME = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)


def _shipment() -> Shipment:
    return Shipment(
        shipment_id="S1",
        cargo_type=CargoType.VACCINE,
        origin=Location(lat=13.0827, lon=80.2707, name="Chennai"),
        destination=Location(lat=12.9716, lon=77.5946, name="Bengaluru"),
        holdover_spec=HoldoverSpec(min_temp=2.0, max_temp=8.0, max_excursion_time=3600),
    )


def _reading(
    temp: float,
    offset_seconds: float = 0.0,
    compressor: str = "failed",
    reading_id: str = "r",
) -> SensorReading:
    return SensorReading(
        reading_id=reading_id,
        shipment_id="S1",
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        temperature=temp,
        humidity=60.0,
        door_state=SensorDoorState.CLOSED,
        compressor_status=CompressorStatus(compressor),
        location=Location(lat=13.0, lon=80.0),
    )


@pytest.fixture()
def engine():
    return POLARISIntelligenceEngine(thermal_model=ThermalModel())


def test_assessment_structure(engine):
    """Every assessment exposes the documented shape."""
    history = [_reading(4.0, 0, reading_id="h0"), _reading(4.1, 60, reading_id="h1")]
    current = _reading(4.2, 120, reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=6.0)

    assert assessment.overall_risk in ("low", "medium", "high", "critical")
    assert 0.0 <= assessment.risk_score <= 1.0
    assert 0.0 <= assessment.confidence <= 1.0
    categories = {f.category for f in assessment.contributing_factors}
    assert {"cold_chain", "trust", "equipment"} <= categories
    assert assessment.recommended_action


def test_recommendation_cites_evidence_ids(engine):
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=6.0)
    assert "[evidence:" in assessment.recommended_action
    # Every cited id must correspond to a real contributing factor.
    factor_ids = {f.id for f in assessment.contributing_factors}
    for factor in assessment.contributing_factors:
        assert factor.id in factor_ids


def test_every_factor_carries_evidence(engine):
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=6.0)
    for factor in assessment.contributing_factors:
        assert factor.evidence, f"factor {factor.id} has no evidence"
        assert factor.level in ("low", "medium", "high", "critical")
        assert factor.weight > 0


def test_cold_chain_low_when_mild_conditions(engine):
    """Mild ambient + failed compressor keeps the thermal projection in band.

    (Equipment stays critical because the compressor status is FAILED —
    that is correct behaviour, asserted in its own test.)
    """
    history = [
        _reading(4.0, 0, reading_id="h0"),
        _reading(4.05, 60, reading_id="h1"),
        _reading(4.1, 120, reading_id="h2"),
    ]
    current = _reading(4.1, 180, reading_id="c")
    assessment = engine.assess(
        _shipment(),
        current,
        history,
        ambient_temp=6.0,
        trust_inputs={
            "hmac_valid": True,
            "physics_consistent": True,
            "historical_consistent": True,
            "fresh": True,
        },
    )
    cold_chain = next(f for f in assessment.contributing_factors if f.category == "cold_chain")
    assert cold_chain.level == "low"
    trust_factor = next(f for f in assessment.contributing_factors if f.category == "trust")
    assert trust_factor.level == "low"


def test_tamper_reading_correlates_to_critical(engine):
    """Valid-looking 4°C report during physical warming → critical + untrusted."""
    # Physics-consistent warming history (compressor failed, hot ambient).
    history = [
        _reading(4.0, 0, reading_id="h0"),
        _reading(6.2, 60, reading_id="h1"),
        _reading(8.4, 120, reading_id="h2"),
    ]
    # Tampered reading claims "safe" 4.0°C while physics says ~10.6°C.
    current = _reading(4.0, 180, reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=32.0)

    assert assessment.overall_risk == "critical"
    trust_factor = next(f for f in assessment.contributing_factors if f.category == "trust")
    assert trust_factor.level == "critical"
    assert assessment.trust is not None
    assert assessment.trust.level == "untrusted"
    # The tamper must be cited in the recommendation.
    assert "trust:1" in assessment.recommended_action


def test_environmental_factor_when_weather_present(engine):
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    weather = {
        "source": "live",
        "aggregate": {
            "temperature": 38.0,  # extreme heat
            "humidity": 50.0,
            "precipitation": 0.0,
            "wind_speed": 10.0,
            "shortwave_radiation": 200.0,
        },
    }
    assessment = engine.assess(
        _shipment(),
        current,
        history,
        ambient_temp=6.0,
        weather=weather,
        route=[_shipment().origin, _shipment().destination],
    )
    categories = {f.category for f in assessment.contributing_factors}
    assert "environmental" in categories
    env = next(f for f in assessment.contributing_factors if f.category == "environmental")
    assert env.level != "low"  # extreme heat must register


def test_environmental_absent_when_no_weather(engine):
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=6.0)
    categories = {f.category for f in assessment.contributing_factors}
    assert "environmental" not in categories
    assert "route" not in categories


def test_route_quality_factor(engine):
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    assessment = engine.assess(
        _shipment(),
        current,
        history,
        ambient_temp=6.0,
        route_quality={"source": "fallback"},
    )
    route = next(f for f in assessment.contributing_factors if f.category == "route")
    assert route.level == "medium"  # degraded routing data


def test_weights_renormalized_without_optional_domains(engine):
    """Missing domains must not silently dilute the risk score."""
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=6.0)
    total_weight = sum(f.weight for f in assessment.contributing_factors)
    assert abs(total_weight - 1.0) < 1e-6


def test_to_dict_serializable(engine):
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=6.0)
    data = assessment.to_dict()
    assert data["overall_risk"] == assessment.overall_risk
    assert isinstance(data["contributing_factors"], list)
    assert data["spoilage"]["level"] == assessment.spoilage.level
    assert data["trust"]["score"] == assessment.trust.score


def test_equipment_failure_detected_in_assessment(engine):
    """A FAILED compressor status must surface as an equipment risk."""
    history = [_reading(4.0, 0, compressor="failed", reading_id="h0")]
    current = _reading(4.1, 60, compressor="failed", reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=6.0)
    equipment = next(f for f in assessment.contributing_factors if f.category == "equipment")
    assert equipment.level == "critical"
    assert equipment.evidence["alert_type"] == "compressor_failed"


def test_active_issues_raise_the_composite_risk_score(engine):
    history = [_reading(4.0, 0, reading_id="h0")]
    current = _reading(4.1, 60, reading_id="c")
    scenarios = [
        "compressor_failure",
        "door_open",
        "weather_stress",
        "sensor_tamper",
        "signal_loss",
    ]

    scores = [
        engine.assess(
            _shipment(), current, history, ambient_temp=40.0,
            active_scenarios=scenarios[:count],
        ).risk_score
        for count in range(len(scenarios) + 1)
    ]
    stacked = engine.assess(
        _shipment(), current, history, ambient_temp=40.0,
        active_scenarios=scenarios,
    )

    assert all(later > earlier for earlier, later in zip(scores, scores[1:])), scores
    assert stacked.risk_score > 0.49
    assert {factor.id for factor in stacked.contributing_factors if factor.category == "scenario"} == {
        f"scenario:{scenario_id}" for scenario_id in scenarios
    }


# ----------------------------------------------------------------------
# Equipment monitor: thermostat-aware physics expectation
# ----------------------------------------------------------------------
def test_healthy_holding_window_not_flagged_with_setpoint():
    """Healthy thermostat-controlled cargo is not an unreported failure.

    Regression: the engine holds the band around the setpoint while the
    monitor's expectation ran full-blast cooling. The mismatch read as
    "cargo deviates above the physics expectation — possible unreported
    failure" and pushed an overall-high verdict onto a healthy truck.
    """
    monitor = EquipmentHealthMonitor(thermal_model=ThermalModel())
    temps = [4.9, 5.0, 4.9, 5.0, 4.9, 5.0]
    timestamps = [float(i * 120) for i in range(len(temps))]  # 600 s window
    alert = monitor.detect_failure(
        compressor_status=CompressorStatus.WORKING,
        temperature_history=temps,
        timestamps=timestamps,
        ambient_temp=32.0,
        setpoint_temp=5.0,
    )
    assert not alert.has_alert


def test_unreported_failure_still_flagged_with_setpoint():
    """The core invariant survives: working status + warming cargo = alert."""
    monitor = EquipmentHealthMonitor(thermal_model=ThermalModel())
    temps = [5.0, 6.0, 7.0, 8.0, 9.0, 10.0]  # secretly warming
    timestamps = [float(i * 120) for i in range(len(temps))]
    alert = monitor.detect_failure(
        compressor_status=CompressorStatus.WORKING,
        temperature_history=temps,
        timestamps=timestamps,
        ambient_temp=32.0,
        setpoint_temp=5.0,
    )
    assert alert.has_alert
    assert alert.alert_type in (
        "warming_faster_than_expected",
        "warming_while_working",
    )


def test_healthy_working_telemetry_equipment_factor_low(engine):
    """Assessment-level regression: in-band working telemetry stays low."""
    history = [
        _reading(4.9, 0, compressor="working", reading_id="h0"),
        _reading(5.0, 120, compressor="working", reading_id="h1"),
        _reading(4.9, 240, compressor="working", reading_id="h2"),
        _reading(5.0, 360, compressor="working", reading_id="h3"),
        _reading(4.9, 480, compressor="working", reading_id="h4"),
        _reading(5.0, 600, compressor="working", reading_id="h5"),
    ]
    current = _reading(5.0, 720, compressor="working", reading_id="c")
    assessment = engine.assess(_shipment(), current, history, ambient_temp=32.0)
    equipment = next(
        f for f in assessment.contributing_factors if f.category == "equipment"
    )
    assert equipment.level == "low"


def test_off_compressor_not_treated_as_working(engine):
    """OFF telemetry must not be reported as a compressor failure."""
    history = [_reading(4.0, 0, compressor="off", reading_id="h0")]
    current = _reading(4.0, 60, compressor="off", reading_id="c")

    assessment = engine.assess(
        _shipment(),
        current,
        history,
        ambient_temp=32.0,
    )

    equipment = next(
        f for f in assessment.contributing_factors
        if f.category == "equipment"
    )

    assert equipment.level != "critical"
    assert equipment.evidence.get("alert_type") != "compressor_failed"


def test_off_compressor_passes_off_state_to_spoilage_predictor(
    engine,
    monkeypatch,
):
    """The intelligence engine must pass OFF to the spoilage predictor."""
    from app.core.simulation.thermal import CompressorState

    captured = {}
    original_predict_risk = engine.spoilage_predictor.predict_risk

    def capture_predict_risk(**kwargs):
        captured.update(kwargs)
        return original_predict_risk(**kwargs)

    monkeypatch.setattr(
        engine.spoilage_predictor,
        "predict_risk",
        capture_predict_risk,
    )

    history = [_reading(4.0, 0, compressor="off", reading_id="h0")]
    current = _reading(4.0, 60, compressor="off", reading_id="c")

    engine.assess(
        _shipment(),
        current,
        history,
        ambient_temp=32.0,
    )

    assert captured["compressor_state"] == CompressorState.OFF
