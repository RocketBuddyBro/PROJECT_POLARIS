"""Tests for anomaly detection."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.intelligence.anomaly import AnomalyDetector
from app.core.simulation.thermal import ThermalModel
from app.models.sensor import SensorReading
from app.models.shipment import Location

BASE_TIME = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)


def _reading(
    temp: float,
    offset_seconds: float = 0.0,
    humidity: float = 65.0,
    reading_id: str = "r",
) -> SensorReading:
    return SensorReading(
        reading_id=reading_id,
        shipment_id="S1",
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        temperature=temp,
        humidity=humidity,
        location=Location(lat=13.0, lon=80.0),
    )


@pytest.fixture()
def detector():
    return AnomalyDetector(thermal_model=ThermalModel(), physics_tolerance=2.5)


def test_clean_reading_has_no_anomalies(detector):
    history = [_reading(4.0, i * 60, reading_id=f"h{i}") for i in range(5)]
    current = _reading(4.05, 6 * 60, reading_id="c")
    result = detector.detect_anomalies(current, history)
    assert result.anomalies == []
    assert not result.is_anomalous
    assert result.anomaly_score == 0.0


def test_sudden_jump_detected(detector):
    history = [_reading(4.0, 0, reading_id="h")]
    current = _reading(12.0, 1.5, reading_id="c")  # +8°C in 1.5 s
    result = detector.detect_anomalies(current, history)
    types = [a.type for a in result.anomalies]
    assert "sudden_jump" in types
    jump = next(a for a in result.anomalies if a.type == "sudden_jump")
    assert jump.severity == "high"
    assert jump.evidence["delta"] == 8.0


def test_slow_large_change_is_not_sudden_jump(detector):
    """A 8°C change over an hour is not a 'sudden' jump."""
    history = [_reading(4.0, 0, reading_id="h")]
    current = _reading(12.0, 3600, reading_id="c")
    result = detector.detect_anomalies(current, history)
    types = [a.type for a in result.anomalies]
    assert "sudden_jump" not in types


def test_statistical_outlier_detected(detector):
    history = [_reading(t, i * 60, reading_id=f"h{i}") for i, t in enumerate(
        [4.0, 4.1, 3.9, 4.05, 3.95]
    )]
    current = _reading(10.0, 6 * 60, reading_id="c")
    result = detector.detect_anomalies(current, history)
    types = [a.type for a in result.anomalies]
    assert "statistical_outlier" in types
    outlier = next(a for a in result.anomalies if a.type == "statistical_outlier")
    assert outlier.evidence["z_score"] > 3


def test_flat_readings_detected(detector):
    """Bit-identical runs are suspicious for real sensors."""
    history = [_reading(4.0, i * 2, reading_id=f"h{i}") for i in range(5)]
    current = _reading(4.0, 10, reading_id="c")  # 6th identical value
    result = detector.detect_anomalies(current, history)
    types = [a.type for a in result.anomalies]
    assert "flat_reading" in types
    flat = next(a for a in result.anomalies if a.type == "flat_reading")
    assert flat.evidence["run_length"] == 6


def test_jittery_readings_not_flagged_flat(detector):
    history = [_reading(t, i * 2, reading_id=f"h{i}") for i, t in enumerate(
        [4.0, 4.03, 3.98, 4.01, 3.99]
    )]
    current = _reading(4.02, 10, reading_id="c")
    result = detector.detect_anomalies(current, history)
    types = [a.type for a in result.anomalies]
    assert "flat_reading" not in types


def test_physics_contradiction_detected(detector):
    """Reported 15°C while physics predicts ~4°C → contradiction."""
    history = [_reading(4.0, i * 60, reading_id=f"h{i}") for i in range(3)]
    current = _reading(15.0, 3 * 60, reading_id="c")
    result = detector.detect_anomalies(current, history, ambient_temp=32.0)
    types = [a.type for a in result.anomalies]
    assert "physics_contradiction" in types
    contradiction = next(a for a in result.anomalies if a.type == "physics_contradiction")
    assert contradiction.severity in ("medium", "high")
    assert contradiction.evidence["measured_temp"] == 15.0


def test_physics_consistent_reading_not_flagged(detector):
    """A reading matching the physics step should not be flagged."""
    history = [_reading(4.0, 0, reading_id="h")]
    # Physics step from 4.0°C, working compressor, 32°C ambient, 2 s:
    # dT = (20*28 - 3000)/150000 * 2 ≈ -0.0327 → ~3.97
    current = _reading(3.97, 2, reading_id="c")
    result = detector.detect_anomalies(current, history, ambient_temp=32.0)
    types = [a.type for a in result.anomalies]
    assert "physics_contradiction" not in types


def test_anomaly_score_bounded(detector):
    history = [_reading(4.0, i * 60, reading_id=f"h{i}") for i in range(5)]
    current = _reading(25.0, 6 * 60, reading_id="c")
    result = detector.detect_anomalies(current, history)
    assert 0.0 <= result.anomaly_score <= 1.0
    assert result.is_anomalous


def test_empty_history_no_crash(detector):
    current = _reading(4.0, reading_id="c")
    result = detector.detect_anomalies(current, [])
    assert result.anomalies == []
    assert not result.is_anomalous

def test_compressor_off_maps_to_off(detector):
    from app.core.simulation.thermal import CompressorState
    from app.models.sensor import CompressorStatus

    reading = _reading(4.0)
    reading = reading.model_copy(update={"compressor_status": CompressorStatus.OFF})

    assert detector._compressor_state(reading) == CompressorState.OFF
