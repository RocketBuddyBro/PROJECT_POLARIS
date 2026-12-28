"""Tests for environmental risk assessment."""

from app.core.intelligence.environmental import EnvironmentalRiskAssessor
from app.models.shipment import Location

import pytest


@pytest.fixture()
def assessor():
    return EnvironmentalRiskAssessor()


CHENNAI = Location(lat=13.0827, lon=80.2707, name="Chennai")
BENGALURU = Location(lat=12.9716, lon=77.5946, name="Bengaluru")


def _weather(temp=28.0, humidity=60.0, precipitation=0.0, wind=15.0, solar=300.0, source="live"):
    return {
        "source": source,
        "fetched_at": "2026-12-28T10:00:00+00:00",
        "is_stale": False,
        "data": {
            "temperature": temp,
            "humidity": humidity,
            "precipitation": precipitation,
            "wind_speed": wind,
            "shortwave_radiation": solar,
        },
    }


def test_normal_conditions_low_risk(assessor):
    risk = assessor.assess_current_risk(CHENNAI, _weather())
    assert risk.level == "low"
    assert risk.confidence > 0.5


def test_extreme_heat_high_risk(assessor):
    risk = assessor.assess_current_risk(CHENNAI, _weather(temp=38.0))
    assert risk.level == "high"
    assert any("heat" in f.lower() for f in risk.factors)
    assert risk.recommendations


def test_extreme_cold_flagged(assessor):
    risk = assessor.assess_current_risk(CHENNAI, _weather(temp=-15.0))
    assert risk.level in ("medium", "high")
    assert any("cold" in f.lower() or "freeze" in f.lower() for f in risk.factors)


def test_heavy_precipitation(assessor):
    risk = assessor.assess_current_risk(CHENNAI, _weather(precipitation=15.0))
    assert risk.level != "low"
    assert any("precipitation" in f.lower() for f in risk.factors)


def test_high_wind(assessor):
    risk = assessor.assess_current_risk(CHENNAI, _weather(wind=60.0))
    assert risk.level != "low"
    assert any("wind" in f.lower() for f in risk.factors)


def test_high_solar_radiation(assessor):
    risk = assessor.assess_current_risk(CHENNAI, _weather(solar=800.0))
    assert risk.level != "low"
    assert any("solar" in f.lower() or "radiation" in f.lower() for f in risk.factors)


def test_no_data_low_confidence(assessor):
    risk = assessor.assess_current_risk(CHENNAI, None)
    assert risk.level == "low"
    assert risk.confidence <= 0.3
    assert "unavailable" in " ".join(risk.factors).lower() or "unknown" in " ".join(
        risk.recommendations
    ).lower()


def test_stale_data_reduces_confidence(assessor):
    fresh = assessor.assess_current_risk(CHENNAI, _weather(temp=38.0, source="live"))
    stale = assessor.assess_current_risk(CHENNAI, _weather(temp=38.0, source="stale"))
    assert stale.confidence < fresh.confidence


def test_space_weather_gps_risk_escalates(assessor):
    space = {
        "source": "live",
        "data": {
            "risk_level": "high",
            "reason": "R3 radio blackout warning",
            "contributing_alerts": [],
        },
    }
    risk = assessor.assess_current_risk(CHENNAI, _weather(), space_weather=space)
    assert risk.level == "high"
    assert any("space weather" in f.lower() or "gnss" in f.lower() for f in risk.factors)


def test_route_risk_with_aggregate(assessor):
    route_weather = {
        "source": "live",
        "fetched_at": "2026-12-28T10:00:00+00:00",
        "is_stale": False,
        "points": [],
        "aggregate": {
            "temperature": 36.0,
            "humidity": 50.0,
            "precipitation": 0.0,
            "wind_speed": 10.0,
            "shortwave_radiation": 200.0,
        },
    }
    risk = assessor.assess_route_risk([CHENNAI, BENGALURU], route_weather)
    assert risk.level == "high"


def test_route_risk_no_data(assessor):
    risk = assessor.assess_route_risk([CHENNAI, BENGALURU], None)
    assert risk.confidence <= 0.3


def test_route_risk_empty_route(assessor):
    risk = assessor.assess_route_risk([], None)
    assert risk.level == "low"
    assert risk.recommendations == []


def test_worst_point_selected_without_aggregate(assessor):
    route_weather = {
        "source": "live",
        "is_stale": False,
        "points": [
            {"lat": 13.0, "lon": 80.0, "source": "live", "data": {"temperature": 25.0}},
            {"lat": 12.9, "lon": 77.5, "source": "live", "data": {"temperature": 40.0}},
        ],
    }
    risk = assessor.assess_route_risk([CHENNAI, BENGALURU], route_weather)
    assert risk.level == "high"