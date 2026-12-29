"""Spoilage risk prediction for cold-chain cargo.

Deterministic, physics-based risk assessment. Two entry points:

- ``predict_risk``: assess risk from an observed temperature history
  against the cargo's excursion budget.
- ``predict_trajectory_risk``: project the future with the thermal model
  and predict whether the safe band will be breached.

Risk levels: low / medium / high / critical. Probabilities are documented
heuristics over the excursion budget — not calibrated statistical models.
"""

from dataclasses import dataclass
from typing import List, Optional

from app.core.intelligence.cargo_profiles import CargoProfile, CargoProfileManager
from app.core.intelligence.holdover import HoldoverEstimate, HoldoverEstimator
from app.core.simulation.thermal import (
    CompressorState,
    DoorState,
    ThermalModel,
)


@dataclass(frozen=True)
class SpoilageRisk:
    """Explainable spoilage risk assessment."""

    level: str  # "low" | "medium" | "high" | "critical"
    probability: float  # 0-1, documented heuristic
    holdover_remaining: Optional[float]  # seconds; None = unknown/exhausted
    reason: str
    predicted_temp_1hr: Optional[float]  # °C, None if not computed
    temperature_trend: str  # "rising" | "stable" | "falling"
    excursion_seconds: float = 0.0  # cumulative time outside safe band
    excursion_budget: float = 0.0  # cargo max_excursion_time


_LEVEL_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _trend(temperature_history: List[float]) -> str:
    """Classify trend from the last few readings (least-squares slope)."""
    values = list(temperature_history)[-10:]
    if len(values) < 2:
        return "stable"
    n = len(values)
    mean_x = (n - 1) / 2.0
    mean_y = sum(values) / n
    numerator = sum((i - mean_x) * (v - mean_y) for i, v in enumerate(values))
    denominator = sum((i - mean_x) ** 2 for i in range(n))
    if denominator == 0:
        return "stable"
    slope_per_sample = numerator / denominator
    # ~0.05 °C per sample separates meaningful trend from sensor noise.
    if slope_per_sample > 0.05:
        return "rising"
    if slope_per_sample < -0.05:
        return "falling"
    return "stable"


class SpoilagePredictor:
    """Predict cargo spoilage risk from history and physics projection."""

    def __init__(
        self,
        thermal_model: Optional[ThermalModel] = None,
        profile_manager: Optional[CargoProfileManager] = None,
        holdover_estimator: Optional[HoldoverEstimator] = None,
    ) -> None:
        self.thermal_model = thermal_model or ThermalModel()
        self.profiles = profile_manager or CargoProfileManager()
        self.holdover = holdover_estimator or HoldoverEstimator(
            thermal_model=self.thermal_model, profile_manager=self.profiles
        )

    # ------------------------------------------------------------------
    # History-based assessment
    # ------------------------------------------------------------------
    def predict_risk(
        self,
        temperature_history: List[float],
        cargo_type: str,
        time_in_transit: float = 0.0,
        ambient_temp: float = 30.0,
        compressor_state: CompressorState = CompressorState.WORKING,
        door_state: DoorState = DoorState.CLOSED,
        timestamps: Optional[List[float]] = None,
    ) -> SpoilageRisk:
        """Assess spoilage risk from observed temperature history.

        ``timestamps`` (seconds since start) lets us integrate the actual
        time spent outside the safe band; without them we assume the
        history covers ``time_in_transit`` uniformly.
        """
        profile = self.profiles.get_profile(cargo_type)
        history = [t for t in temperature_history if t is not None]
        if not history:
            return SpoilageRisk(
                level="low",
                probability=0.0,
                holdover_remaining=None,
                reason="No temperature history available; risk unknown.",
                predicted_temp_1hr=None,
                temperature_trend="stable",
                excursion_budget=float(profile.max_excursion_time),
            )

        current_temp = history[-1]
        trend = _trend(history)

        # Cumulative excursion time.
        if timestamps and len(timestamps) == len(history) and len(history) >= 2:
            excursion_seconds = 0.0
            for i, temp in enumerate(history):
                if not profile.is_within_range(temp):
                    span = timestamps[min(i + 1, len(timestamps) - 1)] - timestamps[i]
                    excursion_seconds += max(0.0, span)
        else:
            # Uniform coverage fallback: fraction of samples outside band ×
            # reported transit time.
            outside = sum(1 for t in history if not profile.is_within_range(t))
            excursion_seconds = (outside / len(history)) * max(time_in_transit, 0.0)

        # Freeze excursion is immediately critical for most cold cargo.
        if profile.is_freeze_excursion(current_temp):
            return SpoilageRisk(
                level="critical",
                probability=1.0,
                holdover_remaining=0.0,
                reason=(
                    f"Freeze excursion detected: {current_temp:.1f}°C below "
                    f"freeze threshold {profile.freeze_threshold:.1f}°C for "
                    f"{profile.cargo_type} cargo."
                ),
                predicted_temp_1hr=None,
                temperature_trend=trend,
                excursion_seconds=excursion_seconds,
                excursion_budget=float(profile.max_excursion_time),
            )

        outside_now = not profile.is_within_range(current_temp)
        budget = float(profile.max_excursion_time)
        ratio = excursion_seconds / budget if budget > 0 else 1.0

        # Holdover projection under current conditions. The cargo setpoint
        # (safe-band midpoint) lets the thermal model cycle a working
        # compressor instead of projecting an unbounded full-blast freeze.
        setpoint = (profile.min_temp + profile.max_temp) / 2.0
        estimate = self.holdover.estimate_remaining_time(
            current_temp=current_temp,
            ambient_temp=ambient_temp,
            compressor_state=compressor_state,
            door_state=door_state,
            cargo_type=cargo_type,
            setpoint_temp=setpoint,
        )

        predicted_temp_1hr = self.predict_temperature(
            current_temp,
            ambient_temp,
            compressor_state,
            door_state,
            seconds=3600,
            setpoint_temp=setpoint,
        )

        # ---- Level determination (documented heuristics) ----
        reasons: List[str] = []
        if outside_now:
            level = "critical"
            probability = 1.0
            reasons.append(
                f"Current temperature {current_temp:.1f}°C is outside the "
                f"{profile.min_temp:.0f}-{profile.max_temp:.0f}°C safe band."
            )
        elif ratio >= 0.75:
            level = "high"
            probability = min(0.9, 0.6 + 0.3 * ratio)
            reasons.append(
                f"{ratio * 100:.0f}% of the {budget / 3600:.1f}h excursion budget "
                f"consumed."
            )
        elif estimate.remaining_seconds is not None and estimate.remaining_seconds <= 3600:
            # Projected band exit within the next hour. Escalate to high only
            # when the excursion budget is also partly consumed; otherwise a
            # fresh shipment gets medium ("approaching limit").
            if ratio >= 0.25:
                level = "high"
                probability = min(0.9, 0.6 + 0.3 * ratio)
            else:
                level = "medium"
                probability = 0.4
            reasons.append(
                f"Projected safe-band exit in {estimate.remaining_seconds / 60:.0f} "
                f"min under current conditions ({ratio * 100:.0f}% of excursion "
                f"budget consumed)."
            )
        elif ratio >= 0.5:
            level = "medium"
            probability = min(0.6, 0.3 + 0.4 * ratio)
            reasons.append(
                f"{ratio * 100:.0f}% of the {budget / 3600:.1f}h excursion budget consumed."
            )
        else:
            level = "low"
            probability = min(0.25, 0.05 + 0.3 * ratio)
            reasons.append(
                "Within safe band with ample excursion budget remaining."
            )

        if trend == "rising" and level == "low":
            # Warming inside the band: bump one notch of caution only when
            # the projection also shows an approach to the boundary.
            if estimate.remaining_seconds is not None and estimate.remaining_seconds <= 7200:
                level = "medium"
                probability = max(probability, 0.35)
                reasons.append(
                    f"Temperature rising with band exit projected within 2 hours."
                )

        if not reasons:
            reasons.append("Within safe range, no excursions recorded.")

        return SpoilageRisk(
            level=level,
            probability=round(probability, 3),
            holdover_remaining=estimate.remaining_seconds,
            reason=" ".join(reasons),
            predicted_temp_1hr=round(predicted_temp_1hr, 2) if predicted_temp_1hr is not None else None,
            temperature_trend=trend,
            excursion_seconds=round(excursion_seconds, 1),
            excursion_budget=budget,
        )

    # ------------------------------------------------------------------
    # Physics-trajectory assessment
    # ------------------------------------------------------------------
    def predict_trajectory_risk(
        self,
        current_temp: float,
        ambient_temp: float,
        compressor_working: bool,
        cargo_type: str,
        physics_model: Optional[ThermalModel] = None,
        door_state: DoorState = DoorState.CLOSED,
    ) -> SpoilageRisk:
        """Predict future spoilage risk using the physics model.

        Projects the temperature trajectory; the 1-hour projected value and
        the holdover estimate drive the risk level.
        """
        model = physics_model or self.thermal_model
        profile = self.profiles.get_profile(cargo_type)
        compressor_state = (
            CompressorState.WORKING if compressor_working else CompressorState.FAILED
        )

        setpoint = (profile.min_temp + profile.max_temp) / 2.0
        predicted_1hr = self.predict_temperature(
            current_temp,
            ambient_temp,
            compressor_state,
            door_state,
            seconds=3600,
            setpoint_temp=setpoint,
        )

        estimate = self.holdover.estimate_remaining_time(
            current_temp=current_temp,
            ambient_temp=ambient_temp,
            compressor_state=compressor_state,
            door_state=door_state,
            cargo_type=cargo_type,
            setpoint_temp=setpoint,
        )

        if estimate.is_exhausted:
            level = "critical"
            probability = 1.0
            reason = (
                f"Current temperature {current_temp:.1f}°C already outside the "
                f"{profile.min_temp:.0f}-{profile.max_temp:.0f}°C safe band."
            )
        elif (
            predicted_1hr is not None
            and not profile.is_within_range(predicted_1hr)
        ):
            level = "high"
            probability = 0.75
            reason = (
                f"Projected temperature in 1 hour ({predicted_1hr:.1f}°C) would "
                f"leave the {profile.min_temp:.0f}-{profile.max_temp:.0f}°C safe band."
            )
        elif estimate.remaining_seconds is not None and estimate.remaining_seconds <= 7200:
            level = "medium"
            probability = 0.45
            reason = (
                f"Safe band exit projected in {estimate.remaining_seconds / 60:.0f} "
                f"minutes under current conditions."
            )
        else:
            level = "low"
            probability = 0.1
            reason = "Physics projection keeps cargo inside the safe band."

        trend = "rising" if predicted_1hr is not None and predicted_1hr > current_temp else (
            "falling" if predicted_1hr is not None and predicted_1hr < current_temp else "stable"
        )

        return SpoilageRisk(
            level=level,
            probability=probability,
            holdover_remaining=estimate.remaining_seconds,
            reason=reason,
            predicted_temp_1hr=round(predicted_1hr, 2) if predicted_1hr is not None else None,
            temperature_trend=trend,
            excursion_budget=float(profile.max_excursion_time),
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def predict_temperature(
        self,
        current_temp: float,
        ambient_temp: float,
        compressor_state: CompressorState,
        door_state: DoorState,
        seconds: float = 3600,
        setpoint_temp: Optional[float] = None,
    ) -> float:
        """Project internal temperature ``seconds`` ahead via the thermal model.

        ``setpoint_temp`` enables the thermostat cycling so a working
        compressor holds the cargo band instead of projecting a full-blast
        freeze; without it the projection runs the compressor at full
        capacity (legacy behaviour).
        """
        trajectory = self.thermal_model.simulate_trajectory(
            initial_temp=current_temp,
            ambient_temp=ambient_temp,
            compressor_state=compressor_state,
            door_state=door_state,
            duration=seconds,
            time_step=60.0,
            setpoint_temp=setpoint_temp,
        )
        if not trajectory:
            return current_temp
        return trajectory[-1][1]