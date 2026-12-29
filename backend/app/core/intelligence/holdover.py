"""Holdover time estimation for cold-chain shipments.

Estimates how long cargo can remain inside its safe temperature band
under a set of current conditions, using the existing thermal model to
project the internal temperature trajectory. Physics-based only — no
random extrapolation.
"""

from dataclasses import dataclass
from typing import Optional

from app.core.intelligence.cargo_profiles import CargoProfile, CargoProfileManager
from app.core.simulation.thermal import (
    CompressorState,
    DoorState,
    ThermalModel,
)


@dataclass(frozen=True)
class HoldoverEstimate:
    """Result of a holdover time estimate."""

    remaining_seconds: Optional[float]  # None = already outside the safe band
    is_exhausted: bool  # already outside the safe band
    current_temp: float
    safe_max_temp: float
    safe_min_temp: float
    method: str  # "physics_projection" | "outside_range_now"
    assumptions: str


# Integration horizon for projections (seconds). 6 hours covers
# typical last-mile legs; beyond that confidence drops anyway.
_MAX_PROJECTION_SECONDS = 6 * 3600
_PROJECTION_STEP_SECONDS = 60.0


class HoldoverEstimator:
    """Estimate remaining holdover time with a physics projection."""

    def __init__(
        self,
        thermal_model: Optional[ThermalModel] = None,
        profile_manager: Optional[CargoProfileManager] = None,
    ) -> None:
        self.thermal_model = thermal_model or ThermalModel()
        self.profiles = profile_manager or CargoProfileManager()

    def estimate_remaining_time(
        self,
        current_temp: float,
        ambient_temp: float,
        compressor_state: CompressorState,
        door_state: DoorState,
        cargo_type: str,
        setpoint_temp: Optional[float] = None,
    ) -> HoldoverEstimate:
        """Estimate seconds until internal temperature leaves the safe band.

        Projects the thermal trajectory forward in coarse steps using the
        existing thermal model. The first crossing of ``max_temp`` or
        ``min_temp`` ends the estimate. ``remaining_seconds`` is capped at
        the projection horizon (meaning "at least the horizon") when the
        temperature never leaves the band.

        ``setpoint_temp`` enables thermostat cycling for a working
        compressor (defaults to the safe-band midpoint); without it the
        projection runs the compressor at full capacity and a healthy
        shipment appears to freeze on paper within minutes.
        """
        profile = self.profiles.get_profile(cargo_type)

        if setpoint_temp is None:
            setpoint_temp = (profile.min_temp + profile.max_temp) / 2.0

        if current_temp > profile.max_temp or current_temp < profile.min_temp:
            return HoldoverEstimate(
                remaining_seconds=None,
                is_exhausted=True,
                current_temp=current_temp,
                safe_max_temp=profile.max_temp,
                safe_min_temp=profile.min_temp,
                method="outside_range_now",
                assumptions="Temperature already outside the cargo safe band.",
            )

        temp = current_temp
        elapsed = 0.0
        while elapsed < _MAX_PROJECTION_SECONDS:
            dt = min(_PROJECTION_STEP_SECONDS, _MAX_PROJECTION_SECONDS - elapsed)
            temp = self.thermal_model.calculate_temperature_step(
                temp, ambient_temp, compressor_state, door_state, dt,
                setpoint_temp=setpoint_temp,
            )
            elapsed += dt

            if temp > profile.max_temp:
                return HoldoverEstimate(
                    remaining_seconds=elapsed,
                    is_exhausted=False,
                    current_temp=current_temp,
                    safe_max_temp=profile.max_temp,
                    safe_min_temp=profile.min_temp,
                    method="physics_projection",
                    assumptions=(
                        f"Lumped thermal model; {compressor_state.value} compressor, "
                        f"{door_state.value} door, ambient {ambient_temp:.1f}°C held constant, "
                        f"thermostat setpoint {setpoint_temp:.1f}°C. "
                        "Not an authoritative measurement."
                    ),
                )
            if temp < profile.min_temp:
                return HoldoverEstimate(
                    remaining_seconds=elapsed,
                    is_exhausted=False,
                    current_temp=current_temp,
                    safe_max_temp=profile.max_temp,
                    safe_min_temp=profile.min_temp,
                    method="physics_projection",
                    assumptions=(
                        f"Lumped thermal model; projected freeze crossing. "
                        f"{compressor_state.value} compressor, {door_state.value} door."
                    ),
                )

        # Never leaves the band within the horizon: report the horizon.
        return HoldoverEstimate(
            remaining_seconds=_MAX_PROJECTION_SECONDS,
            is_exhausted=False,
            current_temp=current_temp,
            safe_max_temp=profile.max_temp,
            safe_min_temp=profile.min_temp,
            method="physics_projection",
            assumptions=(
                f"Temperature stays inside the safe band for at least "
                f"{_MAX_PROJECTION_SECONDS / 3600:.0f}h under assumed conditions."
            ),
        )

    def estimate_from_reading(self, reading, ambient_temp: float, cargo_type: str) -> HoldoverEstimate:
        """Convenience overload taking a SensorReading-like object."""
        from app.models.sensor import CompressorStatus, DoorState as SensorDoorState

        compressor_state = {
            CompressorStatus.WORKING: CompressorState.WORKING,
            CompressorStatus.OFF: CompressorState.OFF,
            CompressorStatus.DEGRADED: CompressorState.DEGRADED,
            CompressorStatus.FAILED: CompressorState.FAILED,
        }.get(reading.compressor_status, CompressorState.WORKING)
        door_state = {
            SensorDoorState.OPEN: DoorState.OPEN,
            SensorDoorState.CLOSED: DoorState.CLOSED,
        }.get(reading.door_state, DoorState.CLOSED)

        return self.estimate_remaining_time(
            current_temp=reading.temperature,
            ambient_temp=ambient_temp,
            compressor_state=compressor_state,
            door_state=door_state,
            cargo_type=cargo_type,
        )