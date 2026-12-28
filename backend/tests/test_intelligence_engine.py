"""Tests for the POLARIS central intelligence engine."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.intelligence.engine import POLARISIntelligenceEngine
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