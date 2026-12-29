"""Anomaly detection for sensor readings.

Detects four classes of suspicious behaviour:

1. **Physics contradiction** — reading deviates from what the thermal
   model predicts given the previous state (uses ``validate_physics``).
2. **Statistical outlier** — temperature more than 3σ from the recent
   baseline.
3. **Suspiciously flat / perfect readings** — long runs of bit-identical
   values, which real sensors with noise never produce.
4. **Sudden impossible jumps** — temperature change larger than 5°C
   within 2 seconds, physically impossible for this thermal mass.

Deterministic and explainable: every anomaly carries evidence.
"""

import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.core.simulation.thermal import (
    CompressorState,
    DoorState,
    ThermalModel,
)
from app.models.sensor import SensorReading


@dataclass(frozen=True)
class Anomaly:
    """A single detected anomaly with evidence."""

    type: str  # "physics_contradiction" | "statistical_outlier" | "flat_reading" | "sudden_jump"
    severity: str  # "low" | "medium" | "high"
    description: str
    evidence: Dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class AnomalyResult:
    """Aggregate anomaly detection result."""

    anomalies: List[Anomaly]
    anomaly_score: float  # 0-1
    is_anomalous: bool


# Thresholds (documented, tunable via module constants).
_SUDDEN_JUMP_DELTA = 5.0  # °C
_SUDDEN_JUMP_WINDOW_S = 2.0  # seconds
_OUTLIER_SIGMAS = 3.0
_FLAT_RUN_THRESHOLD = 6  # consecutive identical values
_MIN_HISTORY_FOR_STATS = 5

_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}
_TYPE_WEIGHT = {
    "physics_contradiction": 0.5,
    "sudden_jump": 0.4,
    "statistical_outlier": 0.3,
    "flat_reading": 0.25,
}


class AnomalyDetector:
    """Rule-based anomaly detector over sensor reading streams."""

    def __init__(
        self,
        thermal_model: Optional[ThermalModel] = None,
        physics_tolerance: float = 2.5,
        outlier_window: int = 50,
    ) -> None:
        self.thermal_model = thermal_model or ThermalModel()
        self.physics_tolerance = physics_tolerance
        self.outlier_window = outlier_window

    def detect_anomalies(
        self,
        current_reading: SensorReading,
        history: List[SensorReading],
        physics_model: Optional[ThermalModel] = None,
        ambient_temp: float = 30.0,
    ) -> AnomalyResult:
        """Run all detectors against ``current_reading`` with its history.

        ``history`` should be ordered oldest → newest and exclude the
        current reading.
        """
        model = physics_model or self.thermal_model
        anomalies: List[Anomaly] = []

        anomalies.extend(self._check_sudden_jump(current_reading, history))
        anomalies.extend(self._check_statistical_outlier(current_reading, history))
        anomalies.extend(self._check_flat_readings(current_reading, history))
        anomalies.extend(
            self._check_physics_contradiction(
                current_reading, history, model, ambient_temp
            )
        )

        score = 0.0
        for anomaly in anomalies:
            score += _TYPE_WEIGHT.get(anomaly.type, 0.2) * (
                0.5 + 0.5 * (_SEVERITY_RANK.get(anomaly.severity, 1) / 2.0)
            )
        anomaly_score = min(1.0, round(score, 3))
        is_anomalous = any(
            _SEVERITY_RANK.get(a.severity, 0) >= 1 for a in anomalies
        )

        return AnomalyResult(
            anomalies=anomalies,
            anomaly_score=anomaly_score,
            is_anomalous=is_anomalous,
        )

    # ------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------
    def _check_sudden_jump(
        self,
        current: SensorReading,
        history: List[SensorReading],
    ) -> List[Anomaly]:
        if not history:
            return []
        previous = history[-1]
        delta = abs(current.temperature - previous.temperature)
        if delta <= _SUDDEN_JUMP_DELTA:
            return []

        dt = (current.timestamp - previous.timestamp).total_seconds()
        if 0 <= dt <= _SUDDEN_JUMP_WINDOW_S:
            return [
                Anomaly(
                    type="sudden_jump",
                    severity="high",
                    description=(
                        f"Temperature changed {delta:.1f}°C in {dt:.1f}s — "
                        f"physically impossible for this thermal mass."
                    ),
                    evidence={
                        "previous_temp": previous.temperature,
                        "current_temp": current.temperature,
                        "delta": round(delta, 2),
                        "elapsed_seconds": dt,
                    },
                )
            ]
        return []

    def _check_statistical_outlier(
        self,
        current: SensorReading,
        history: List[SensorReading],
    ) -> List[Anomaly]:
        window = history[-self.outlier_window:]
        if len(window) < _MIN_HISTORY_FOR_STATS:
            return []
        temps = [r.temperature for r in window]
        mean = statistics.fmean(temps)
        stdev = statistics.pstdev(temps)
        if stdev < 1e-6:
            # Degenerate baseline: identical history, any deviation is odd
            # but without spread we cannot compute σ; skip silently.
            return []
        z = abs(current.temperature - mean) / stdev
        if z > _OUTLIER_SIGMAS:
            return [
                Anomaly(
                    type="statistical_outlier",
                    severity="medium" if z < 5 else "high",
                    description=(
                        f"Temperature {current.temperature:.1f}°C is {z:.1f}σ from "
                        f"the recent baseline (μ={mean:.2f}°C, σ={stdev:.2f}°C)."
                    ),
                    evidence={
                        "temperature": current.temperature,
                        "baseline_mean": round(mean, 3),
                        "baseline_stdev": round(stdev, 3),
                        "z_score": round(z, 2),
                        "window_size": len(window),
                    },
                )
            ]
        return []

    def _check_flat_readings(
        self,
        current: SensorReading,
        history: List[SensorReading],
    ) -> List[Anomaly]:
        """Detect runs of bit-identical values (real sensors always jitter)."""
        sequence = history[-(_FLAT_RUN_THRESHOLD - 1):] + [current]
        temps = [r.temperature for r in sequence]
        if len(temps) < _FLAT_RUN_THRESHOLD:
            return []
        if len(set(temps)) == 1:
            return [
                Anomaly(
                    type="flat_reading",
                    severity="medium",
                    description=(
                        f"{len(temps)} consecutive identical temperature readings "
                        f"({temps[0]}°C) — suspiciously perfect for a real sensor."
                    ),
                    evidence={
                        "run_length": len(temps),
                        "temperature": temps[0],
                        "humidity_values": [r.humidity for r in sequence],
                    },
                )
            ]
        return []

    def _check_physics_contradiction(
        self,
        current: SensorReading,
        history: List[SensorReading],
        model: ThermalModel,
        ambient_temp: float,
    ) -> List[Anomaly]:
        """Compare reading against the physics-model expectation."""
        if not history:
            return []
        previous = history[-1]
        dt = max(0.0, (current.timestamp - previous.timestamp).total_seconds())
        # Cap projection window: a stale baseline predicts poorly.
        dt = min(dt, 60.0)

        compressor_state = self._compressor_state(current)
        door_state = self._door_state(previous)
        predicted = model.calculate_temperature_step(
            previous.temperature,
            ambient_temp,
            compressor_state,
            door_state,
            dt,
        )

        result = model.validate_physics(
            current.temperature, predicted, tolerance=self.physics_tolerance
        )
        if result["valid"]:
            return []

        deviation = result["deviation"]
        # Severity: anything beyond 1.5× tolerance is treated as a likely
        # forgery rather than sensor noise (the model's own noise is ~0.1°C).
        severity = "medium" if deviation <= 1.5 * self.physics_tolerance else "high"
        return [
            Anomaly(
                type="physics_contradiction",
                severity=severity,
                description=(
                    f"Reading contradicts physics model: measured "
                    f"{current.temperature:.1f}°C vs predicted {predicted:.1f}°C "
                    f"(deviation {deviation:.1f}°C > tolerance "
                    f"{self.physics_tolerance}°C). {result['reason']}."
                ),
                evidence={
                    "measured_temp": current.temperature,
                    "predicted_temp": round(predicted, 2),
                    "deviation": round(deviation, 2),
                    "tolerance": self.physics_tolerance,
                    "ambient_temp": ambient_temp,
                    "compressor_state": compressor_state.value,
                },
            )
        ]

    # ------------------------------------------------------------------
    # Mapping helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _compressor_state(reading: SensorReading) -> CompressorState:
        from app.models.sensor import CompressorStatus

        return {
            CompressorStatus.WORKING: CompressorState.WORKING,
            CompressorStatus.OFF: CompressorState.OFF,
            CompressorStatus.DEGRADED: CompressorState.DEGRADED,
            CompressorStatus.FAILED: CompressorState.FAILED,
        }.get(reading.compressor_status, CompressorState.WORKING)

    @staticmethod
    def _door_state(reading: SensorReading) -> DoorState:
        from app.models.sensor import DoorState as SensorDoorState

        return {
            SensorDoorState.OPEN: DoorState.OPEN,
            SensorDoorState.CLOSED: DoorState.CLOSED,
        }.get(reading.door_state, DoorState.CLOSED)