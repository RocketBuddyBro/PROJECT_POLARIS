"""Tests for physics cross-validation of sensor readings."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.security.physics_validator import PhysicsValidator
from app.core.simulation.thermal import ThermalModel
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)
from app.models.shipment import Location

BASE_TIME = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)


def _reading(
    temp: float,
    humidity: float = 65.0,
    offset_seconds: float = 0.0,
    door: str = "closed",
    compressor: str = "working",
    reading_id: str = "r",
) -> SensorReading:
    return SensorReading(
        reading_id=reading_id,
        shipment_id="S1",
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        temperature=temp,
        humidity=humidity,
        door_state=SensorDoorState(door),
        compressor_status=CompressorStatus(compressor),
        location=Location(lat=13.0, lon=80.0),
    )


@pytest.fixture()
def validator():
    return PhysicsValidator(thermal_model=ThermalModel(), temperature_tolerance=2.5)


def test_consistent_reading_passes(validator):
    previous = _reading(4.0, offset_seconds=0, reading_id="prev")
    # Physics step from 4.0°C, working, closed, 32°C ambient, 2 s ≈ 3.97
    current = _reading(3.97, offset_seconds=2, reading_id="curr")
    result = validator.validate_reading(current, previous, ambient_temp=32.0)
    assert result.valid
    assert result.contradictions == []


def test_temperature_contradiction_detected(validator):
    previous = _reading(4.0, offset_seconds=0, reading_id="prev")
    current = _reading(15.0, offset_seconds=2, reading_id="curr")  # impossible jump
    result = validator.validate_reading(current, previous, ambient_temp=32.0)
    assert not result.valid
    assert any("temperature" in c.lower() for c in result.contradictions)
    temp_check = next(c for c in result.checks if c["name"] == "temperature")
    assert temp_check["passed"] is False
    assert temp_check["deviation"] > 2.5


def test_no_previous_reading_skips_temperature_check(validator):
    current = _reading(4.0, humidity=50.0, reading_id="solo")
    result = validator.validate_reading(current, None, ambient_temp=32.0)
    # Absolute humidity check still runs; 50% closed-door is fine.
    assert result.valid


def test_door_open_humidity_drop_contradiction(validator):
    previous = _reading(4.0, humidity=70.0, offset_seconds=0, reading_id="prev")
    current = _reading(
        4.0,
        humidity=60.0,  # dropped 10%RH while door open
        offset_seconds=2,
        door="open",
        reading_id="curr",
    )
    result = validator.validate_reading(current, previous, ambient_temp=32.0)
    assert not result.valid
    assert any("humidity" in c.lower() for c in result.contradictions)


def test_door_open_humidity_rise_is_consistent(validator):
    previous = _reading(4.0, humidity=65.0, offset_seconds=0, reading_id="prev")
    current = _reading(
        4.0,
        humidity=80.0,  # moist air influx
        offset_seconds=2,
        door="open",
        reading_id="curr",
    )
    result = validator.validate_reading(current, previous, ambient_temp=32.0)
    humidity_check = next(c for c in result.checks if c["name"] == "humidity")
    assert humidity_check["passed"] is True


def test_closed_door_humidity_spike_contradiction(validator):
    previous = _reading(4.0, humidity=60.0, offset_seconds=0, reading_id="prev")
    current = _reading(
        4.0,
        humidity=90.0,  # +30%RH with door closed: no moisture source
        offset_seconds=2,
        door="closed",
        reading_id="curr",
    )
    result = validator.validate_reading(current, previous, ambient_temp=32.0)
    assert not result.valid
    assert any("humidity" in c.lower() for c in result.contradictions)


def test_saturated_humidity_closed_door_flagged(validator):
    current = _reading(4.0, humidity=95.0, door="closed", reading_id="solo")
    result = validator.validate_reading(current, None, ambient_temp=32.0)
    assert not result.valid
    assert any("humidity" in c.lower() for c in result.contradictions)


def test_door_open_no_response_flagged(validator):
    """Door opens but nothing changes at all — bit-identical readings."""
    previous = _reading(4.0, humidity=65.0, offset_seconds=0, door="closed", reading_id="prev")
    current = _reading(4.0, humidity=65.0, offset_seconds=2, door="open", reading_id="curr")
    result = validator.validate_reading(current, previous, ambient_temp=32.0)
    assert not result.valid
    assert any("door" in c.lower() for c in result.contradictions)


def test_checks_always_reported(validator):
    previous = _reading(4.0, offset_seconds=0, reading_id="prev")
    current = _reading(15.0, offset_seconds=2, reading_id="curr")
    result = validator.validate_reading(current, previous, ambient_temp=32.0)
    names = {c["name"] for c in result.checks}
    assert {"temperature", "humidity", "door_consistency"} <= names