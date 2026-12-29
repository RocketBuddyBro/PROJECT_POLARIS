"""Tests for holdover time estimation."""

from app.core.intelligence.holdover import (
    HoldoverEstimator,
    _MAX_PROJECTION_SECONDS,
)
from app.core.simulation.thermal import CompressorState, DoorState, ThermalModel
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)
from app.models.shipment import Location
from datetime import datetime, timezone

import pytest


@pytest.fixture()
def estimator():
    return HoldoverEstimator(thermal_model=ThermalModel())


def _reading(temp: float, **kwargs) -> SensorReading:
    return SensorReading(
        reading_id="r1",
        shipment_id="S1",
        timestamp=datetime.now(timezone.utc),
        temperature=temp,
        humidity=60.0,
        location=Location(lat=13.0, lon=80.0),
        **kwargs,
    )


def test_already_outside_range_is_exhausted(estimator):
    result = estimator.estimate_remaining_time(
        current_temp=9.5,  # above vaccine max 8.0
        ambient_temp=32.0,
        compressor_state=CompressorState.WORKING,
        door_state=DoorState.CLOSED,
        cargo_type="vaccine",
    )
    assert result.is_exhausted
    assert result.remaining_seconds is None
    assert result.method == "outside_range_now"


def test_failed_compressor_warms_toward_boundary(estimator):
    """With cooling off, 4°C cargo in 32°C ambient crosses 8°C in ~18 min."""
    result = estimator.estimate_remaining_time(
        current_temp=4.0,
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
        door_state=DoorState.CLOSED,
        cargo_type="vaccine",
    )
    assert not result.is_exhausted
    assert result.remaining_seconds is not None
    # Analytic estimate: dT/dt = UA*(Ta-T)/C ≈ 20*28/150000 ≈ 0.0037 °C/s
    # → ~1070 s to cross 4°C. Allow generous band for Euler stepping.
    assert 600 < result.remaining_seconds < 1800
    assert result.method == "physics_projection"


def test_working_compressor_with_thermostat_holds_band(estimator):
    """A working compressor cycles around the setpoint — no paper freeze.

    Legacy full-blast cooling drove the projection below the 2°C freeze
    threshold within minutes (the -42°C artifact behind the false
    "safe-band exit in 3 min" verdict). With the thermostat wired to the
    cargo band midpoint, a healthy projection reaches the horizon.
    """
    result = estimator.estimate_remaining_time(
        current_temp=4.0,
        ambient_temp=32.0,
        compressor_state=CompressorState.WORKING,
        door_state=DoorState.CLOSED,
        cargo_type="vaccine",
    )
    assert not result.is_exhausted
    assert result.remaining_seconds == _MAX_PROJECTION_SECONDS


def test_door_open_speeds_warming(estimator):
    closed = estimator.estimate_remaining_time(
        current_temp=4.0,
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
        door_state=DoorState.CLOSED,
        cargo_type="vaccine",
    )
    open_door = estimator.estimate_remaining_time(
        current_temp=4.0,
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
        door_state=DoorState.OPEN,
        cargo_type="vaccine",
    )
    assert (
        open_door.remaining_seconds is not None
        and closed.remaining_seconds is not None
        and open_door.remaining_seconds < closed.remaining_seconds
    )


def test_estimates_are_deterministic(estimator):
    """Same inputs must produce identical outputs (no randomness)."""
    kwargs = dict(
        current_temp=4.0,
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
        door_state=DoorState.CLOSED,
        cargo_type="vaccine",
    )
    first = estimator.estimate_remaining_time(**kwargs)
    second = estimator.estimate_remaining_time(**kwargs)
    assert first.remaining_seconds == second.remaining_seconds


def test_estimate_from_reading_mapping(estimator):
    reading = _reading(
        4.0,
        compressor_status=CompressorStatus.FAILED,
        door_state=SensorDoorState.CLOSED,
    )
    result = estimator.estimate_from_reading(reading, ambient_temp=32.0, cargo_type="vaccine")
    assert not result.is_exhausted
    assert result.remaining_seconds is not None


def test_frozen_cargo_thaw_projection():
    estimator = HoldoverEstimator(thermal_model=ThermalModel())
    result = estimator.estimate_remaining_time(
        current_temp=-20.0,  # within frozen band -25..-15
        ambient_temp=32.0,
        compressor_state=CompressorState.FAILED,
        door_state=DoorState.CLOSED,
        cargo_type="frozen",
    )
    assert not result.is_exhausted
    assert result.remaining_seconds is not None
    assert result.remaining_seconds > 0

def test_estimate_from_reading_off_compressor_mapping(estimator):
    reading = _reading(
        4.0,
        compressor_status=CompressorStatus.OFF,
        door_state=SensorDoorState.CLOSED,
    )

    result = estimator.estimate_from_reading(
        reading, ambient_temp=32.0, cargo_type="vaccine"
    )

    expected = estimator.estimate_remaining_time(
        current_temp=4.0,
        ambient_temp=32.0,
        compressor_state=CompressorState.OFF,
        door_state=DoorState.CLOSED,
        cargo_type="vaccine",
    )

    assert result.remaining_seconds == expected.remaining_seconds
    assert result.method == expected.method
