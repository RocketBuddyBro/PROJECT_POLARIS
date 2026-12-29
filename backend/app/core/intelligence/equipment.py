"""Refrigeration equipment health monitoring.

Detects compressor failure and degradation from reported status plus
observed thermal behaviour. Key insight: a compressor *reporting*
"working" while the cargo warms faster than physics allows is itself a
failure signal (unreported failure or sensor lie).

Behavioural detection integrates the thermal model across the whole
observation window and compares the endpoint — rate-of-change over short
windows is dominated by sensor noise (±0.1°C per reading), so the
integrated-deviation approach is the noise-robust one.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.core.simulation.thermal import (
    CompressorState,
    ThermalModel,
)
from app.models.sensor import CompressorStatus, SensorReading


@dataclass(frozen=True)
class EquipmentAlert:
    """Equipment health finding."""

    has_alert: bool
    alert_type: Optional[str]  # "compressor_failed" | "compressor_degraded" | "warming_faster_than_expected" | "warming_while_working"
    severity: Optional[str]  # "low" | "medium" | "high" | "critical"
    reason: Optional[str]
    evidence: Dict[str, object] = field(default_factory=dict)


# Behavioural detection thresholds (documented, noise-aware):
# - Minimum observation window: 8 s (shorter windows are noise-dominated).
# - Deviation > 1.5°C above the physics expectation while "working"
#   indicates an unreported failure (sensor noise is ~0.1°C/reading).
# - Deviation > 0.75°C is a low-severity "keep monitoring" note.
_MIN_WINDOW_SECONDS = 8.0
_DEVIATION_HIGH = 1.5
_DEVIATION_LOW = 0.75


class EquipmentHealthMonitor:
    """Monitor refrigeration equipment health from readings."""

    def __init__(
        self,
        thermal_model: Optional[ThermalModel] = None,
        ambient_temp: float = 30.0,
    ) -> None:
        self.thermal_model = thermal_model or ThermalModel()
        self.ambient_temp = ambient_temp

    def detect_failure(
        self,
        compressor_status: CompressorStatus,
        temperature_history: List[float],
        timestamps: Optional[List[float]] = None,
        ambient_temp: Optional[float] = None,
        door_open: bool = False,
        setpoint_temp: Optional[float] = None,
    ) -> EquipmentAlert:
        """Detect equipment problems from status + temperature history.

        ``temperature_history``/``timestamps`` must be aligned and cover a
        window of at least ``_MIN_WINDOW_SECONDS`` for behavioural checks;
        otherwise only status-based detection runs.

        ``setpoint_temp`` makes the physics expectation thermostat-aware:
        a working compressor cycles around the cargo setpoint instead of
        running at full capacity, so the expectation holds the band.
        Without it the expectation assumes full-blast cooling, which a
        healthy thermostat-controlled cargo legitimately runs warmer
        than — that mismatch would look like an unreported failure.
        """
        ambient = ambient_temp if ambient_temp is not None else self.ambient_temp

        # 1. Explicit reported failure / degradation.
        if compressor_status == CompressorStatus.FAILED:
            return EquipmentAlert(
                has_alert=True,
                alert_type="compressor_failed",
                severity="critical",
                reason="Refrigeration compressor reported FAILED — cargo will warm "
                       "toward ambient if not addressed.",
                evidence={"compressor_status": compressor_status.value},
            )
        if compressor_status == CompressorStatus.DEGRADED:
            return EquipmentAlert(
                has_alert=True,
                alert_type="compressor_degraded",
                severity="medium",
                reason="Compressor reported DEGRADED — reduced cooling capacity; "
                       "monitor holdover margin.",
                evidence={"compressor_status": compressor_status.value},
            )

        # An OFF compressor is not necessarily a failure.
        # Skip behavioural checks that assume active cooling.
        if compressor_status == CompressorStatus.OFF:
            return EquipmentAlert(
                has_alert=False,
                alert_type=None,
                severity=None,
                reason="Compressor is OFF; active-cooling behavioural checks skipped.",
                evidence={"compressor_status": compressor_status.value},
            )

        # 2. Behavioural checks need a noise-robust observation window.
        if (
            len(temperature_history) < 2
            or not timestamps
            or len(timestamps) != len(temperature_history)
        ):
            return EquipmentAlert(has_alert=False, alert_type=None, severity=None, reason=None)

        span = timestamps[-1] - timestamps[0]
        if span < _MIN_WINDOW_SECONDS:
            return EquipmentAlert(has_alert=False, alert_type=None, severity=None, reason=None)

        # Integrate the physics expectation from the window start to the end
        # (compressor reported working, current door state, thermostat
        # cycling around the cargo setpoint when supplied). Stepped
        # integration is required because thermostat cycling is
        # state-dependent; with no setpoint the conditions stay constant
        # and the stepped exact solution composes to the same result as a
        # single step across the window.
        door_state = _door_state(door_open)
        trajectory = self.thermal_model.simulate_trajectory(
            initial_temp=temperature_history[0],
            ambient_temp=ambient,
            compressor_state=CompressorState.WORKING,
            door_state=door_state,
            duration=span,
            time_step=60.0,
            setpoint_temp=setpoint_temp,
        )
        predicted = trajectory[-1][1] if trajectory else temperature_history[0]
        deviation = temperature_history[-1] - predicted

        # 3. Warming much faster than physics allows while "working".
        if deviation > _DEVIATION_HIGH:
            return EquipmentAlert(
                has_alert=True,
                alert_type="warming_faster_than_expected",
                severity="high",
                reason=(
                    f"Cargo deviates {deviation:.2f}°C above the physics expectation "
                    f"over {span:.0f}s while compressor reports working — possible "
                    f"unreported failure."
                ),
                evidence={
                    "deviation_c": round(deviation, 3),
                    "window_seconds": round(span, 1),
                    "observed_temp": temperature_history[-1],
                    "predicted_temp": round(predicted, 2),
                    "threshold_c": _DEVIATION_HIGH,
                    "ambient_temp": ambient,
                },
            )

        # 4. Mild sustained deviation: low-severity monitoring note.
        if deviation > _DEVIATION_LOW:
            return EquipmentAlert(
                has_alert=True,
                alert_type="warming_while_working",
                severity="low",
                reason=(
                    f"Cargo running {deviation:.2f}°C above physics expectation "
                    f"over {span:.0f}s — within tolerance but monitor trend."
                ),
                evidence={
                    "deviation_c": round(deviation, 3),
                    "window_seconds": round(span, 1),
                },
            )

        return EquipmentAlert(has_alert=False, alert_type=None, severity=None, reason=None)

    def check_reading(self, reading: SensorReading, ambient_temp: Optional[float] = None) -> EquipmentAlert:
        """Convenience: run detection on a single reading (status-only checks)."""
        return self.detect_failure(
            compressor_status=reading.compressor_status,
            temperature_history=[reading.temperature],
            ambient_temp=ambient_temp,
            door_open=reading.door_state.value == "open",
        )


def _door_state(open_: bool):
    from app.core.simulation.thermal import DoorState

    return DoorState.OPEN if open_ else DoorState.CLOSED