"""Tests for the cargo thermostat (``setpoint_temp``) wiring.

Regression cover for the −42 °C projection artifact: with no setpoint a
working compressor runs at full capacity forever, so the model's
full-cooling equilibrium (~ambient − 150 °C at default parameters)
sat far below any real cargo band. Hour-long projections therefore
"freed" perfectly healthy vaccine shipments on paper (predicted
−42 °C, "safe-band exit in 3 min"), and the risk layer amplified it.

The thermostat cycles a WORKING/DEGRADED compressor around the cargo
setpoint (safe-band midpoint). Legacy behaviour is preserved for
callers that pass no setpoint, and FAILED compressors still warm
unchecked — the demo's failure drama must survive.
"""

import pytest

from app.core.intelligence.holdover import (
    HoldoverEstimator,
    _MAX_PROJECTION_SECONDS,
)
from app.core.intelligence.spoilage import SpoilagePredictor
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import (
    CompressorState,
    DoorState,
    ThermalModel,
)
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment

VACCINE_MIN = 2.0
VACCINE_MAX = 8.0


def _shipment() -> Shipment:
    return Shipment(
        shipment_id="THERMO-001",
        cargo_type=CargoType.VACCINE,
        origin=Location(lat=13.0827, lon=80.2707, name="Chennai"),
        destination=Location(lat=12.9716, lon=77.5946, name="Bengaluru"),
        holdover_spec=HoldoverSpec(
            min_temp=VACCINE_MIN, max_temp=VACCINE_MAX, max_excursion_time=3600
        ),
    )


class TestThermostatStep:
    """ThermalModel.calculate_temperature_step / simulate_trajectory."""

    def test_working_compressor_holds_band_with_setpoint(self):
        model = ThermalModel()
        trajectory = model.simulate_trajectory(
            initial_temp=5.0,
            ambient_temp=32.0,
            compressor_state=CompressorState.WORKING,
            door_state=DoorState.CLOSED,
            duration=3600.0,
            time_step=60.0,
            setpoint_temp=5.0,
        )
        temps = [t for _, t in trajectory]
        # Every projected minute stays inside the 2–8 °C vaccine band.
        assert all(VACCINE_MIN <= t <= VACCINE_MAX for t in temps)

    def test_without_setpoint_legacy_full_blast_drift_unchanged(self):
        model = ThermalModel()
        trajectory = model.simulate_trajectory(
            initial_temp=5.0,
            ambient_temp=32.0,
            compressor_state=CompressorState.WORKING,
            door_state=DoorState.CLOSED,
            duration=3600.0,
            time_step=60.0,
        )
        # No setpoint → legacy full-capacity cooling, equilibrium far
        # below any cargo band. Callers that don't opt in are unchanged.
        assert trajectory[-1][1] < 0.0

    def test_failed_compressor_still_warms_with_setpoint(self):
        # The thermostat must not mask a failed compressor.
        model = ThermalModel()
        trajectory = model.simulate_trajectory(
            initial_temp=5.0,
            ambient_temp=32.0,
            compressor_state=CompressorState.FAILED,
            door_state=DoorState.CLOSED,
            duration=3600.0,
            time_step=60.0,
            setpoint_temp=5.0,
        )
        temps = [t for _, t in trajectory]
        assert temps[-1] > 5.0
        assert temps == sorted(temps)  # monotonically warming

    def test_invalid_setpoint_rejected(self):
        model = ThermalModel()
        with pytest.raises(ValueError):
            model.calculate_temperature_step(
                4.0,
                32.0,
                CompressorState.WORKING,
                DoorState.CLOSED,
                1.0,
                setpoint_temp=float("nan"),
            )


class TestSpoilageWithThermostat:
    """SpoilagePredictor healthy projections stay in-band."""

    def test_healthy_vaccine_projection_stays_in_band(self):
        predictor = SpoilagePredictor()
        risk = predictor.predict_risk(
            temperature_history=[4.8, 4.9, 5.0, 4.9, 5.0],
            cargo_type="vaccine",
            ambient_temp=32.0,
        )
        # The −42 °C artifact is gone: the 1-hour projection holds the band.
        assert risk.predicted_temp_1hr is not None
        assert VACCINE_MIN <= risk.predicted_temp_1hr <= VACCINE_MAX
        assert risk.level == "low"
        assert "safe-band exit" not in risk.reason

    def test_failed_compressor_projection_warms_not_freezes(self):
        predictor = SpoilagePredictor()
        risk = predictor.predict_risk(
            temperature_history=[5.0, 5.5, 6.0, 6.5],
            cargo_type="vaccine",
            ambient_temp=32.0,
            compressor_state=CompressorState.FAILED,
        )
        # A failed compressor warms toward ambient — honest escalation,
        # not a freeze projection.
        assert risk.predicted_temp_1hr is not None
        assert risk.predicted_temp_1hr > 6.5
        assert risk.level in ("medium", "high")

    def test_trajectory_risk_healthy_is_low(self):
        predictor = SpoilagePredictor()
        risk = predictor.predict_trajectory_risk(
            current_temp=5.0,
            ambient_temp=32.0,
            compressor_working=True,
            cargo_type="vaccine",
        )
        assert risk.level == "low"
        assert risk.predicted_temp_1hr is not None
        assert VACCINE_MIN <= risk.predicted_temp_1hr <= VACCINE_MAX


class TestHoldoverWithThermostat:
    """HoldoverEstimator reaches the horizon for healthy cargo."""

    def test_healthy_projection_reaches_horizon(self):
        estimator = HoldoverEstimator()
        estimate = estimator.estimate_remaining_time(
            current_temp=5.0,
            ambient_temp=32.0,
            compressor_state=CompressorState.WORKING,
            door_state=DoorState.CLOSED,
            cargo_type="vaccine",
        )
        assert not estimate.is_exhausted
        # Previously this returned ~180s ("freeze crossing") for a healthy
        # truck; the thermostat-cycled projection never leaves the band.
        assert estimate.remaining_seconds == _MAX_PROJECTION_SECONDS

    def test_failed_compressor_still_reports_band_exit(self):
        estimator = HoldoverEstimator()
        estimate = estimator.estimate_remaining_time(
            current_temp=6.5,
            ambient_temp=32.0,
            compressor_state=CompressorState.FAILED,
            door_state=DoorState.CLOSED,
            cargo_type="vaccine",
        )
        assert not estimate.is_exhausted
        assert estimate.remaining_seconds is not None
        assert estimate.remaining_seconds < _MAX_PROJECTION_SECONDS


class TestEngineThermostat:
    """SimulationEngine wires the shipment's safe-band midpoint."""

    def test_start_seeds_setpoint_from_holdover_spec(self):
        engine = SimulationEngine(ThermalModel())
        state = engine.start_simulation(_shipment(), initial_temp=5.0)
        assert state.setpoint_temp == pytest.approx(5.0)

    def test_simulation_holds_band_with_working_compressor(self):
        engine = SimulationEngine(ThermalModel())
        state = engine.start_simulation(_shipment(), initial_temp=5.0)
        # 300 ticks × 2s = 10 minutes of physics. Without the thermostat
        # this drifts below the band toward the full-cooling equilibrium.
        for _ in range(300):
            engine._update_simulation(state)
        assert VACCINE_MIN <= state.current_temp <= VACCINE_MAX

    def test_failed_compressor_still_warms_in_simulation(self):
        engine = SimulationEngine(ThermalModel())
        state = engine.start_simulation(_shipment(), initial_temp=5.0)
        state.compressor_state = CompressorState.FAILED
        for _ in range(300):
            engine._update_simulation(state)
        assert state.current_temp > 5.0
