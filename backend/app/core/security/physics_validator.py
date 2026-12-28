"""Physics cross-validation for sensor readings.

Wraps the existing ``ThermalModel`` to check whether a reading is
*physically consistent* with the previous state:

1. **Temperature** — measured vs. physics-projected (via
   ``ThermalModel.validate_physics``).
2. **Humidity correlation** — door opening admits moist air, so humidity
   should not collapse while the door is open; a sealed container with
   near-saturation humidity is suspicious.
3. **Door state consistency** — an "open" door with no humidity response
   (or a "closed" door with a sudden humidity spike) contradicts the
   physical behaviour of a refrigerated box.

This is the layer that catches *validly signed but physically false*
telemetry: HMAC proves origin, physics proves plausibility.
"""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.core.simulation.thermal import ThermalModel
from app.models.sensor import SensorReading


@dataclass(frozen=True)
class PhysicsValidationResult:
    """Aggregate cross-validation result."""

    valid: bool
    checks: List[Dict[str, object]] = field(default_factory=list)
    contradictions: List[str] = field(default_factory=list)


# Documented thresholds.
_HUMIDITY_DOOR_OPEN_DROP = 5.0  # %RH drop while door open is contradictory
_SATURATED_HUMIDITY_CLOSED = 90.0  # %RH with door closed is suspicious
_HUMIDITY_SPIKE_CLOSED = 15.0  # %RH jump while door closed is suspicious
_CLOSED_COOLING_TEMP_RISE = 1.5  # °C rise with closed door + working compressor
_CLOSED_COOLING_MIN_DT = 4.0  # seconds between samples for cooling-state check
_MAX_TRUCK_SPEED_KMH = 180.0  # plausible upper bound for road reefer GPS jumps


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two lat/lon points in kilometres."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


class PhysicsValidator:
    """Cross-validate readings against thermal physics expectations."""

    def __init__(
        self,
        thermal_model: Optional[ThermalModel] = None,
        temperature_tolerance: float = 2.5,
    ) -> None:
        self.thermal_model = thermal_model or ThermalModel()
        self.temperature_tolerance = temperature_tolerance

    def validate_reading(
        self,
        reading: SensorReading,
        previous: Optional[SensorReading] = None,
        ambient_temp: float = 30.0,
        tolerance: Optional[float] = None,
    ) -> PhysicsValidationResult:
        """Validate one reading, optionally against the previous reading.

        Without a previous reading only absolute-consistency checks run
        (e.g. saturated humidity with a closed door).
        """
        tol = tolerance if tolerance is not None else self.temperature_tolerance
        checks: List[Dict[str, object]] = []
        contradictions: List[str] = []

        checks.append(self._temperature_check(reading, previous, ambient_temp, tol, contradictions))
        if previous is not None:
            checks.append(self._humidity_check(reading, previous, contradictions))
            checks.append(self._door_consistency_check(reading, previous, contradictions))
            checks.append(self._compressor_thermal_check(reading, previous, contradictions))
            checks.append(self._gps_movement_check(reading, previous, contradictions))
        else:
            checks.append(self._absolute_humidity_check(reading, contradictions))

        return PhysicsValidationResult(
            valid=not contradictions,
            checks=[c for c in checks if c is not None],
            contradictions=contradictions,
        )

    # ------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------
    def _temperature_check(
        self,
        reading: SensorReading,
        previous: Optional[SensorReading],
        ambient_temp: float,
        tolerance: float,
        contradictions: List[str],
    ) -> Dict[str, object]:
        if previous is None:
            return {"name": "temperature", "passed": True, "detail": "No previous reading; skipped."}

        dt = max(0.0, (reading.timestamp - previous.timestamp).total_seconds())
        dt = min(dt, 60.0)  # cap stale-baseline projections

        from app.core.intelligence.anomaly import AnomalyDetector

        compressor_state = AnomalyDetector._compressor_state(reading)
        door_state = AnomalyDetector._door_state(previous)
        predicted = self.thermal_model.calculate_temperature_step(
            previous.temperature, ambient_temp, compressor_state, door_state, dt
        )
        result = self.thermal_model.validate_physics(
            reading.temperature, predicted, tolerance=tolerance
        )
        if not result["valid"]:
            contradictions.append(
                f"Temperature contradiction: measured {reading.temperature:.1f}°C vs "
                f"predicted {predicted:.1f}°C (deviation {result['deviation']:.1f}°C)."
            )
        return {
            "name": "temperature",
            "passed": result["valid"],
            "detail": result["reason"],
            "measured": reading.temperature,
            "predicted": round(predicted, 2),
            "deviation": round(result["deviation"], 2),
        }

    def _humidity_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Door-open moisture influx vs. observed humidity change."""
        door_open_now = reading.door_state.value == "open"
        door_open_before = previous.door_state.value == "open"
        delta = reading.humidity - previous.humidity

        passed = True
        detail = "Humidity change consistent with door state."
        if door_open_now and delta < -_HUMIDITY_DOOR_OPEN_DROP:
            passed = False
            detail = (
                f"Door open but humidity dropped {abs(delta):.1f}%RH — "
                f"moist-air influx should raise humidity."
            )
            contradictions.append(f"Humidity contradiction: {detail}")
        elif not door_open_now and not door_open_before and delta > _HUMIDITY_SPIKE_CLOSED:
            passed = False
            detail = (
                f"Humidity spiked {delta:.1f}%RH with door closed — "
                f"no physical moisture source."
            )
            contradictions.append(f"Humidity contradiction: {detail}")
        return {"name": "humidity", "passed": passed, "detail": detail, "delta_rh": round(delta, 1)}

    def _door_consistency_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Door state changes should have observable thermal/humidity effects."""
        door_now = reading.door_state.value == "open"
        door_before = previous.door_state.value == "open"
        passed = True
        detail = "Door state consistent with observed changes."

        if door_before and not door_now:
            # Closing is fine; no contradiction.
            pass
        elif not door_before and door_now:
            # Opening: expect *some* humidity response soon; if humidity is
            # frozen identical while door opens, that's suspicious.
            if reading.humidity == previous.humidity and reading.temperature == previous.temperature:
                passed = False
                detail = (
                    "Door opened but temperature and humidity are bit-identical "
                    "to the previous reading — no physical response."
                )
                contradictions.append(f"Door consistency contradiction: {detail}")
        return {"name": "door_consistency", "passed": passed, "detail": detail}

    def _compressor_thermal_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Cross-check door + compressor + temperature together.

        A closed container reporting a healthy working compressor should
        not experience a steep upward temperature jump over a short span.
        Catches plausible-looking spoofed states without relying on an
        exact lumped-parameter thermal model.
        """
        door_closed = (
            reading.door_state.value == "closed"
            and previous.door_state.value == "closed"
        )
        compressor_working = (
            reading.compressor_status.value == "working"
            and previous.compressor_status.value == "working"
        )
        dt = max(0.0, (reading.timestamp - previous.timestamp).total_seconds())
        temp_rise = reading.temperature - previous.temperature

        passed = True
        detail = "Compressor, door, and temperature trend agree."
        if (
            door_closed
            and compressor_working
            and dt >= _CLOSED_COOLING_MIN_DT
            and temp_rise >= _CLOSED_COOLING_TEMP_RISE
        ):
            passed = False
            detail = (
                f"Door closed and compressor reports working, yet temperature rose "
                f"{temp_rise:.1f}°C in {dt:.0f}s."
            )
            contradictions.append(f"Cross-sensor contradiction: {detail}")

        return {
            "name": "compressor_thermal_consistency",
            "passed": passed,
            "detail": detail,
            "temp_delta_c": round(temp_rise, 2),
        }

    def _gps_movement_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Cross-check consecutive GPS fixes for impossible teleportation."""
        loc_now = getattr(reading, "location", None)
        loc_prev = getattr(previous, "location", None)
        if loc_now is None or loc_prev is None:
            return {"name": "gps_movement", "passed": True, "detail": "GPS unavailable; skipped."}

        dt = (reading.timestamp - previous.timestamp).total_seconds()
        if dt < 1.0:
            return {"name": "gps_movement", "passed": True, "detail": "Interval too short; skipped."}

        distance_km = _haversine_km(loc_prev.lat, loc_prev.lon, loc_now.lat, loc_now.lon)
        speed_kmh = distance_km / (dt / 3600.0)
        passed = speed_kmh <= _MAX_TRUCK_SPEED_KMH
        detail = f"Implied speed {speed_kmh:.1f} km/h within road-vehicle bounds."
        if not passed:
            detail = (
                f"GPS jump of {distance_km:.2f} km in {dt:.0f}s implies "
                f"{speed_kmh:.0f} km/h (exceeds {_MAX_TRUCK_SPEED_KMH:.0f} km/h limit)."
            )
            contradictions.append(f"GPS consistency contradiction: {detail}")

        return {
            "name": "gps_movement",
            "passed": passed,
            "detail": detail,
            "implied_speed_kmh": round(speed_kmh, 1),
        }

    def _absolute_humidity_check(
        self,
        reading: SensorReading,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Standalone check: saturated humidity with a closed door."""
        door_closed = reading.door_state.value == "closed"
        passed = True
        detail = "Absolute humidity check passed."
        if door_closed and reading.humidity >= _SATURATED_HUMIDITY_CLOSED:
            passed = False
            detail = (
                f"Humidity {reading.humidity:.0f}%RH with door closed is "
                f"suspicious for a refrigerated container (condensation expected "
                f"to lower it)."
            )
            contradictions.append(f"Humidity plausibility: {detail}")
        return {"name": "humidity_absolute", "passed": passed, "detail": detail}