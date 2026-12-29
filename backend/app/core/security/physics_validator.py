
"""Physics cross-validation for sensor readings.

Checks whether sensor telemetry is physically plausible by comparing
observed readings with the thermal model and checking humidity, door,
temperature-rate, and frozen-sensor consistency.

HMAC proves message origin; physics checks whether the reported values
are consistent with the expected behaviour of the refrigerated container.
"""

import math
from dataclasses import dataclass, field
from math import sqrt
from typing import Dict, List, Optional

from app.core.simulation.thermal import ThermalModel
from app.models.sensor import SensorReading


@dataclass(frozen=True)
class PhysicsValidationResult:
    """Aggregate cross-validation result."""

    valid: bool
    checks: List[Dict[str, object]] = field(default_factory=list)
    contradictions: List[str] = field(default_factory=list)


# Humidity thresholds.
_HUMIDITY_DOOR_OPEN_DROP = 5.0
_SATURATED_HUMIDITY_CLOSED = 90.0
_HUMIDITY_SPIKE_CLOSED = 15.0

# Frozen-reading detection thresholds.
_FROZEN_TEMPERATURE_EPSILON = 0.02
_FROZEN_HUMIDITY_EPSILON = 0.1
_FROZEN_MIN_INTERVAL_SECONDS = 30.0
_FROZEN_MIN_EXPECTED_CHANGE = 0.25

# Model uncertainty growth, in degrees Celsius per square root minute.
_MODEL_UNCERTAINTY_PER_SQRT_MINUTE = 0.1

# Minimum wall-clock window for the rate-of-change check. The engine
# advances physics by a fixed step per tick while reading timestamps are
# wall-clock, so short windows mix the two: a normal ±0.2 °C sensor wiggle
# over a ~2 s tick divides out to several °C/min and masquerades as a rate
# contradiction on perfectly healthy cargo. Below this window the absolute
# temperature band check still polices impossible jumps.
_RATE_CHECK_MIN_INTERVAL_SECONDS = 15.0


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
        if temperature_tolerance <= 0:
            raise ValueError("temperature_tolerance must be positive")

        self.thermal_model = thermal_model or ThermalModel()
        self.temperature_tolerance = temperature_tolerance

    def validate_reading(
        self,
        reading: SensorReading,
        previous: Optional[SensorReading] = None,
        ambient_temp: float = 30.0,
        tolerance: Optional[float] = None,
        speed_multiplier: float = 1.0,
    ) -> PhysicsValidationResult:
        """Validate a reading, optionally against its previous reading.

        Without a previous reading, only absolute checks can run.
        """
        tol = tolerance if tolerance is not None else self.temperature_tolerance

        if tol <= 0:
            raise ValueError("tolerance must be positive")

        checks: List[Dict[str, object]] = []
        contradictions: List[str] = []

        temperature_check, predicted, elapsed = self._temperature_check(
            reading,
            previous,
            ambient_temp,
            tol,
            contradictions,
        )
        checks.append(temperature_check)

        if previous is not None:
            checks.append(
                self._temperature_rate_check(
                    reading,
                    previous,
                    predicted,
                    elapsed,
                    tol,
                    contradictions,
                )
            )
            checks.append(
                self._frozen_reading_check(
                    reading,
                    previous,
                    predicted,
                    elapsed,
                    contradictions,
                )
            )
            checks.append(
                self._humidity_check(reading, previous, contradictions)
            )
            checks.append(
                self._door_consistency_check(reading, previous, contradictions)
            )
            checks.append(self._compressor_thermal_check(reading, previous, contradictions))
            checks.append(self._gps_movement_check(reading, previous, contradictions, speed_multiplier=speed_multiplier))
        else:
            checks.append(
                self._absolute_humidity_check(reading, contradictions)
            )

        return PhysicsValidationResult(
            valid=not contradictions,
            checks=checks,
            contradictions=contradictions,
        )

    # ------------------------------------------------------------------
    # Temperature physics
    # ------------------------------------------------------------------
    def _temperature_check(
        self,
        reading: SensorReading,
        previous: Optional[SensorReading],
        ambient_temp: float,
        tolerance: float,
        contradictions: List[str],
    ):
        """Compare measured temperature with the model projection."""
        if previous is None:
            return (
                {
                    "name": "temperature",
                    "passed": True,
                    "detail": "No previous reading; skipped.",
                },
                None,
                0.0,
            )

        actual_elapsed = (
            reading.timestamp - previous.timestamp
        ).total_seconds()

        if actual_elapsed < 0:
            detail = "Reading timestamp precedes the previous reading."
            contradictions.append(f"Timestamp contradiction: {detail}")
            return (
                {
                    "name": "temperature",
                    "passed": False,
                    "detail": detail,
                },
                previous.temperature,
                0.0,
            )

        # Retain the original stale-baseline projection cap.
        elapsed = min(actual_elapsed, 60.0)

        from app.core.intelligence.anomaly import AnomalyDetector

        compressor_state = AnomalyDetector._compressor_state(reading)
        door_state = AnomalyDetector._door_state(previous)

        predicted = self.thermal_model.calculate_temperature_step(
            previous.temperature,
            ambient_temp,
            compressor_state,
            door_state,
            elapsed,
        )

        # The uncertainty band grows slightly with projection duration.
        elapsed_minutes = elapsed / 60.0
        uncertainty = tolerance + (
            _MODEL_UNCERTAINTY_PER_SQRT_MINUTE
            * sqrt(elapsed_minutes)
        )

        deviation = abs(reading.temperature - predicted)
        lower_bound = predicted - uncertainty
        upper_bound = predicted + uncertainty
        passed = lower_bound <= reading.temperature <= upper_bound

        detail = (
            "Measured temperature is within the model uncertainty band."
            if passed
            else (
                "Measured temperature is outside the model uncertainty band."
            )
        )

        if not passed:
            contradictions.append(
                f"Temperature contradiction: measured "
                f"{reading.temperature:.2f}°C versus predicted "
                f"{predicted:.2f}°C (deviation {deviation:.2f}°C; "
                f"allowed uncertainty {uncertainty:.2f}°C)."
            )

        return (
            {
                "name": "temperature",
                "passed": passed,
                "detail": detail,
                "measured": reading.temperature,
                "predicted": round(predicted, 3),
                "deviation": round(deviation, 3),
                "uncertainty": round(uncertainty, 3),
                "lower_bound": round(lower_bound, 3),
                "upper_bound": round(upper_bound, 3),
                "elapsed_seconds": elapsed,
                "projection_capped": actual_elapsed > elapsed,
            },
            predicted,
            elapsed,
        )

    def _temperature_rate_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        predicted: Optional[float],
        elapsed: float,
        tolerance: float,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Compare observed dT/dt with the model-projected dT/dt.

        Short windows (< 15 s) skip the rate comparison entirely: the
        physics step is fixed while timestamps are wall-clock, so any
        sensor noise or tick jitter gets amplified into a fake rate
        contradiction. Impossible jumps in short windows are still
        caught by the absolute temperature band check.
        """
        if elapsed <= 0 or predicted is None:
            return {
                "name": "temperature_rate",
                "passed": True,
                "detail": "Insufficient elapsed time for rate validation.",
            }

        if elapsed < _RATE_CHECK_MIN_INTERVAL_SECONDS:
            return {
                "name": "temperature_rate",
                "passed": True,
                "detail": (
                    f"Interval {elapsed:.1f}s below the "
                    f"{_RATE_CHECK_MIN_INTERVAL_SECONDS:.0f}s minimum "
                    "window; rate check skipped to avoid amplifying "
                    "sensor noise and tick jitter."
                ),
            }

        elapsed_minutes = elapsed / 60.0

        observed_rate = (
            reading.temperature - previous.temperature
        ) / elapsed_minutes

        predicted_rate = (
            predicted - previous.temperature
        ) / elapsed_minutes

        rate_deviation = abs(observed_rate - predicted_rate)

        uncertainty = tolerance + (
            _MODEL_UNCERTAINTY_PER_SQRT_MINUTE
            * sqrt(elapsed_minutes)
        )

        # Express the temperature uncertainty as an allowable rate
        # deviation. Use one minute as the minimum reference interval
        # to avoid amplifying tiny timestamp intervals excessively.
        allowed_rate_deviation = uncertainty / max(elapsed_minutes, 1.0)

        passed = rate_deviation <= allowed_rate_deviation

        detail = (
            "Temperature rate is consistent with the thermal projection."
            if passed
            else (
                "Observed temperature rate differs excessively "
                "from the projected rate."
            )
        )

        if not passed:
            contradictions.append(
                f"Temperature rate contradiction: observed "
                f"{observed_rate:.2f}°C/min versus predicted "
                f"{predicted_rate:.2f}°C/min."
            )

        return {
            "name": "temperature_rate",
            "passed": passed,
            "detail": detail,
            "observed_rate_c_per_min": round(observed_rate, 3),
            "predicted_rate_c_per_min": round(predicted_rate, 3),
            "rate_deviation_c_per_min": round(rate_deviation, 3),
            "allowed_rate_deviation_c_per_min": round(
                allowed_rate_deviation, 3
            ),
        }

    def _frozen_reading_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        predicted: Optional[float],
        elapsed: float,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Detect effectively unchanged readings despite expected change."""
        if predicted is None or elapsed < _FROZEN_MIN_INTERVAL_SECONDS:
            return {
                "name": "frozen_reading",
                "passed": True,
                "detail": "Insufficient evidence to assess frozen readings.",
            }

        temperature_delta = abs(
            reading.temperature - previous.temperature
        )
        humidity_delta = abs(reading.humidity - previous.humidity)
        expected_temperature_delta = abs(
            predicted - previous.temperature
        )

        effectively_unchanged = (
            temperature_delta <= _FROZEN_TEMPERATURE_EPSILON
            and humidity_delta <= _FROZEN_HUMIDITY_EPSILON
        )

        suspicious = (
            effectively_unchanged
            and expected_temperature_delta >= _FROZEN_MIN_EXPECTED_CHANGE
        )

        detail = (
            "Readings show a possible frozen sensor pattern."
            if suspicious
            else "No frozen-reading pattern detected."
        )

        if suspicious:
            contradictions.append(
                "Frozen reading suspicion: temperature and humidity "
                "remain effectively unchanged despite an expected "
                f"temperature change of {expected_temperature_delta:.2f}°C."
            )

        return {
            "name": "frozen_reading",
            "passed": not suspicious,
            "detail": detail,
            "temperature_delta": round(temperature_delta, 3),
            "humidity_delta": round(humidity_delta, 3),
            "expected_temperature_delta": round(
                expected_temperature_delta, 3
            ),
        }

    # ------------------------------------------------------------------
    # Humidity and door consistency
    # ------------------------------------------------------------------
    def _humidity_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Check humidity behaviour against door state."""
        door_open_now = reading.door_state.value == "open"
        door_open_before = previous.door_state.value == "open"
        delta = reading.humidity - previous.humidity

        passed = True
        detail = "Humidity change consistent with door state."

        if door_open_now and delta < -_HUMIDITY_DOOR_OPEN_DROP:
            passed = False
            detail = (
                f"Door open but humidity dropped {abs(delta):.1f}%RH — "
                "moist-air influx should raise humidity."
            )
            contradictions.append(f"Humidity contradiction: {detail}")

        elif (
            not door_open_now
            and not door_open_before
            and delta > _HUMIDITY_SPIKE_CLOSED
        ):
            passed = False
            detail = (
                f"Humidity spiked {delta:.1f}%RH with door closed — "
                "no physical moisture source."
            )
            contradictions.append(f"Humidity contradiction: {detail}")

        return {
            "name": "humidity",
            "passed": passed,
            "detail": detail,
            "delta_rh": round(delta, 1),
        }

    def _door_consistency_check(
        self,
        reading: SensorReading,
        previous: SensorReading,
        contradictions: List[str],
    ) -> Dict[str, object]:
        """Check whether a door opening has any observable response."""
        door_now = reading.door_state.value == "open"
        door_before = previous.door_state.value == "open"

        passed = True
        detail = "Door state consistent with observed changes."

        if not door_before and door_now:
            if (
                reading.humidity == previous.humidity
                and reading.temperature == previous.temperature
            ):
                passed = False
                detail = (
                    "Door opened but temperature and humidity are "
                    "bit-identical to the previous reading — "
                    "no physical response."
                )
                contradictions.append(
                    f"Door consistency contradiction: {detail}"
                )

        return {
            "name": "door_consistency",
            "passed": passed,
            "detail": detail,
        }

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
        speed_multiplier: float = 1.0,
    ) -> Dict[str, object]:
        """Cross-check consecutive GPS fixes for impossible teleportation."""
        loc_now = getattr(reading, "location", None)
        loc_prev = getattr(previous, "location", None)
        if loc_now is None or loc_prev is None:
            return {"name": "gps_movement", "passed": True, "detail": "GPS unavailable; skipped."}

        dt = (reading.timestamp - previous.timestamp).total_seconds()
        if dt < 1.0:
            return {"name": "gps_movement", "passed": True, "detail": "Interval too short; skipped."}

        # In accelerated demo playback, scale elapsed time by speed_multiplier
        # so fast-forward movement is not falsely flagged as GPS spoofing.
        effective_dt = dt * max(1.0, float(speed_multiplier or 1.0))
        distance_km = _haversine_km(loc_prev.lat, loc_prev.lon, loc_now.lat, loc_now.lon)
        speed_kmh = distance_km / (effective_dt / 3600.0)
        passed = speed_kmh <= _MAX_TRUCK_SPEED_KMH
        detail = f"Implied speed {speed_kmh:.1f} km/h within road-vehicle bounds."
        if not passed:
            detail = (
                f"GPS jump of {distance_km:.2f} km in {effective_dt:.0f}s implies "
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
        """Check standalone humidity plausibility."""
        door_closed = reading.door_state.value == "closed"

        passed = True
        detail = "Absolute humidity check passed."

        if (
            door_closed
            and reading.humidity >= _SATURATED_HUMIDITY_CLOSED
        ):
            passed = False
            detail = (
                f"Humidity {reading.humidity:.0f}%RH with door closed "
                "is suspicious for a refrigerated container."
            )
            contradictions.append(
                f"Humidity plausibility: {detail}"
            )

        return {
            "name": "humidity_absolute",
            "passed": passed,
            "detail": detail,
        }
