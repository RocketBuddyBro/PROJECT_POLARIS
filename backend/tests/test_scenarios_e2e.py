"""Phase 4: end-to-end demo-scenario harness.

Drives the REAL ``scenarios/demo_scenarios.json`` definitions through the
full runtime pipeline (engine → telemetry callback → security/intelligence
pipeline → persistence → alerts) with a fast, manually-pumped simulation
loop. Doubles as the demo rehearsal: every beat a judge will see is
asserted here.

Design notes:
- The engine loop is pumped manually (``_tick``) instead of running
  ``engine.run()`` as a task, so tests are deterministic and fast.
- Scenario expiry is wall-clock based inside the engine; ``_expire``
  rewinds ``start_time`` to force expiry without waiting.
- The tamper invariant is asserted in two parts: scenario wiring through
  the engine (fake 4.0°C report + legacy trust marker) and the physics
  contradiction through the runtime (valid HMAC + divergent history).
"""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.api.websocket import manager
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import CompressorState, DoorState, ThermalModel
from app.db.storage import SQLiteStore
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment
from app.runtime import RuntimeState

SID = "E2E-001"

SCENARIO_PATH = next(
    parent / "scenarios" / "demo_scenarios.json"
    for parent in Path(__file__).resolve().parents
    if (parent / "scenarios" / "demo_scenarios.json").exists()
)
SCENARIOS = {
    s["id"]: s for s in json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
}


def _shipment() -> Shipment:
    return Shipment(
        shipment_id=SID,
        cargo_type=CargoType.VACCINE,
        origin=Location(lat=13.0827, lon=80.2707, name="Chennai"),
        destination=Location(lat=12.9716, lon=77.5946, name="Bengaluru"),
        holdover_spec=HoldoverSpec(min_temp=2.0, max_temp=8.0, max_excursion_time=3600),
    )


class _BroadcastRecorder:
    def __init__(self):
        self.calls: list[tuple[str, str, int | None]] = []

    async def __call__(self, shipment_id: str, reading: SensorReading) -> None:
        self.calls.append((shipment_id, reading.reading_id, reading.sequence_number))


def _runtime(tmp_path, monkeypatch, update_interval: float = 0.05):
    store = SQLiteStore(f"sqlite:///{tmp_path / 'e2e.db'}")
    engine = SimulationEngine(
        ThermalModel(), update_interval=update_interval, time_step=0.5
    )
    runtime = RuntimeState(store=store, engine=engine)
    runtime.initialize()
    shipment = _shipment()
    runtime.create_shipment(shipment)
    engine.start_simulation(shipment)
    recorder = _BroadcastRecorder()
    monkeypatch.setattr(manager, "broadcast_telemetry", recorder)
    return runtime, engine, recorder


def _tick(runtime, engine):
    """Pump one simulation tick through the full runtime pipeline."""
    state = engine.simulations[SID]
    engine._update_simulation(state)
    reading = engine.generate_telemetry(state)
    asyncio.run(runtime.handle_telemetry(reading))
    return reading, state


def _apply_scenario(engine, scenario_id: str, duration: float | None = None):
    scenario = SCENARIOS[scenario_id]
    return engine.apply_scenario(
        SID,
        scenario_id,
        duration if duration is not None else scenario["duration"],
        dict(scenario["effects"]),
    )


def _expire_scenarios(engine):
    """Force wall-clock expiry of all active scenarios (no waiting)."""
    for scenario in engine.active_scenarios.get(SID, []):
        if not scenario.completed:
            scenario.start_time -= timedelta(seconds=scenario.duration + 1)


def _alerts_of(runtime, alert_type: str):
    return [a for a in runtime.list_alerts(SID) if a.type.value == alert_type]


# ----------------------------------------------------------------------
# Catalog integrity
# ----------------------------------------------------------------------
def test_demo_scenario_catalog_is_complete():
    assert set(SCENARIOS) == {
        "compressor_failure",
        "door_open",
        "weather_stress",
        "sensor_tamper",
        "signal_loss",
    }


# ----------------------------------------------------------------------
# Scenario → expected outcome
# ----------------------------------------------------------------------
def test_compressor_failure_triggers_equipment_alert(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    for _ in range(2):
        _tick(runtime, engine)

    _apply_scenario(engine, "compressor_failure")
    reading, state = _tick(runtime, engine)

    assert state.compressor_state == CompressorState.FAILED
    assert reading.compressor_status == CompressorStatus.FAILED

    alerts = _alerts_of(runtime, "equipment_failure")
    assert alerts, "compressor failure must raise an equipment_failure alert"
    assert alerts[0].severity.value == "critical"
    assert alerts[0].evidence["alert_type"] == "compressor_failed"

    # Honest failing-compressor telemetry must NOT be flagged as tamper.
    assert not _alerts_of(runtime, "tamper_detected")


def test_sensor_tamper_scenario_wiring_and_invariant(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    for _ in range(2):
        _tick(runtime, engine)

    # 1. Scenario wiring: the engine reports a fake "safe" temperature
    #    and stamps the legacy low-trust marker.
    _apply_scenario(engine, "sensor_tamper", duration=999)
    reading, state = _tick(runtime, engine)
    assert state.tamper_active is True
    assert reading.temperature == 4.0  # fake "safe" report
    assert reading.trust_score == 20  # legacy tamper marker

    # 2. The invariant: an honestly warming cargo (compressor failed)
    #    followed by a suddenly "safe" 4.0°C report contradicts physics
    #    even though the runtime's HMAC signature is VALID.
    last_seq = engine.simulations[SID].sequence_number
    base = datetime.utcnow() + timedelta(seconds=30)

    def _synthetic(temp: float, seq: int, offset_s: float) -> SensorReading:
        return SensorReading(
            reading_id=f"read-syn-{seq}",
            shipment_id=SID,
            timestamp=base + timedelta(seconds=offset_s),
            temperature=temp,
            humidity=60.0,
            door_state=SensorDoorState.CLOSED,
            compressor_status=CompressorStatus.FAILED,
            location=Location(lat=13.0, lon=80.0),
            sequence_number=seq,
        )

    asyncio.run(runtime.handle_telemetry(_synthetic(4.0, last_seq + 5, 0)))
    asyncio.run(runtime.handle_telemetry(_synthetic(6.2, last_seq + 6, 60)))
    asyncio.run(runtime.handle_telemetry(_synthetic(8.4, last_seq + 7, 120)))
    # The lie: physics projects ~8.5°C, the device claims 4.0°C.
    asyncio.run(runtime.handle_telemetry(_synthetic(4.0, last_seq + 8, 180)))

    tamper = _alerts_of(runtime, "tamper_detected")
    assert tamper, "physics-contradicting telemetry must raise tamper_detected"
    assert tamper[-1].evidence["hmac_valid"] is True

    assessment = runtime.get_risk_assessment(SID)
    assert assessment is not None
    assert assessment.trust is not None
    assert assessment.trust.level == "untrusted"


def test_door_open_scenario_no_false_tamper(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    for _ in range(2):
        _tick(runtime, engine)

    _apply_scenario(engine, "door_open")
    reading, state = _tick(runtime, engine)

    assert state.door_state == DoorState.OPEN
    assert reading.door_state == SensorDoorState.OPEN
    # Moist-air influx: humidity should rise toward the +15 spike.
    assert reading.humidity > 70.0

    # A door opening is a physical event, not an attack: no tamper alert,
    # and the trust level stays trusted.
    assert not _alerts_of(runtime, "tamper_detected")
    assessment = runtime.get_risk_assessment(SID)
    assert assessment.trust.level in ("trusted", "suspicious")


def test_weather_stress_scenario_applies_ambient(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    _tick(runtime, engine)

    _apply_scenario(engine, "weather_stress")
    reading, state = _tick(runtime, engine)

    assert state.ambient_temp == 40.0
    # Working compressor still dominates → honest cooling, no tamper.
    assert not _alerts_of(runtime, "tamper_detected")


def test_signal_loss_scenario_queues_then_flushes(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)

    # Healthy baseline: two readings broadcast live.
    for _ in range(2):
        _tick(runtime, engine)
    assert len(recorder.calls) == 2

    # Dead zone: three readings buffered, nothing broadcast live.
    _apply_scenario(engine, "signal_loss")
    for _ in range(3):
        _tick(runtime, engine)
    assert len(recorder.calls) == 2  # no new live deliveries
    assert runtime.store.queue_depth(SID) == 3
    queued_audits = [
        e for e in runtime.list_audit_entries(limit=200)
        if e.event_type == "telemetry_queued_offline"
    ]
    assert len(queued_audits) == 3

    # Reconnect: the next tick expires the scenario, flushes the queue in
    # sequence order, then delivers the live reading.
    _expire_scenarios(engine)
    _tick(runtime, engine)

    assert [call[2] for call in recorder.calls] == [1, 2, 3, 4, 5, 6]
    assert runtime.store.queue_depth(SID) == 0
    flush_audits = [
        e for e in runtime.list_audit_entries(limit=200)
        if e.event_type == "telemetry_flushed"
    ]
    assert len(flush_audits) == 1
    assert flush_audits[0].data["flushed_count"] == 3
    assert flush_audits[0].data["discarded_count"] == 0

    # The whole demo beat leaves a valid audit chain behind.
    verification = runtime.verify_audit_chain()
    assert verification.valid is True


# ----------------------------------------------------------------------
# All five scenarios: effects apply, then reset cleanly on expiry
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "scenario_id",
    ["compressor_failure", "door_open", "weather_stress", "sensor_tamper", "signal_loss"],
)
def test_scenario_effects_apply_and_reset(tmp_path, monkeypatch, scenario_id):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    _tick(runtime, engine)

    _apply_scenario(engine, scenario_id)
    _, state = _tick(runtime, engine)

    # Effects are visible while the scenario is active.
    if scenario_id == "compressor_failure":
        assert state.compressor_state == CompressorState.FAILED
    elif scenario_id == "door_open":
        assert state.door_state == DoorState.OPEN
    elif scenario_id == "weather_stress":
        assert state.ambient_temp == 40.0
    elif scenario_id == "sensor_tamper":
        assert state.tamper_active is True
    elif scenario_id == "signal_loss":
        assert state.signal_loss is True

    # Expiry resets every effect back to nominal.
    _expire_scenarios(engine)
    _, state = _tick(runtime, engine)

    if scenario_id == "compressor_failure":
        assert state.compressor_state == CompressorState.WORKING
    elif scenario_id == "door_open":
        assert state.door_state == DoorState.CLOSED
    elif scenario_id == "weather_stress":
        assert state.ambient_temp == 32.0
    elif scenario_id == "sensor_tamper":
        assert state.tamper_active is False
    elif scenario_id == "signal_loss":
        assert state.signal_loss is False


def test_expiring_one_of_three_scenarios_preserves_motion_and_other_effects(tmp_path, monkeypatch):
    runtime, engine, _ = _runtime(tmp_path, monkeypatch)
    compressor = _apply_scenario(engine, "compressor_failure", duration=300)
    door = _apply_scenario(engine, "door_open", duration=60)
    weather = _apply_scenario(engine, "weather_stress", duration=600)

    _, state = _tick(runtime, engine)
    progress_before_expiry = state.route_progress
    assert state.compressor_state == CompressorState.FAILED
    assert state.door_state == DoorState.OPEN
    assert state.ambient_temp == 40.0

    door.start_time -= timedelta(seconds=door.duration + 1)
    _, state = _tick(runtime, engine)

    assert state.route_progress > progress_before_expiry
    assert state.compressor_state == CompressorState.FAILED
    assert state.door_state == DoorState.CLOSED
    assert state.ambient_temp == 40.0
    assert not compressor.completed
    assert door.completed
    assert not weather.completed


def test_signal_loss_keeps_broadcasting_truck_route_progress(tmp_path, monkeypatch):
    _, engine, _ = _runtime(tmp_path, monkeypatch)
    _apply_scenario(engine, "door_open", duration=999)
    _apply_scenario(engine, "signal_loss", duration=999)
    events = []
    progressed = asyncio.Event()

    async def capture(event):
        events.append(event)
        if event.get("event") == "truck_progress":
            progressed.set()

    engine.add_simulation_event_callback(capture)

    async def run_one_tick():
        task = asyncio.create_task(engine.run())
        await asyncio.wait_for(progressed.wait(), timeout=1)
        engine.stop()
        await task

    asyncio.run(run_one_tick())

    progress_events = [event for event in events if event.get("event") == "truck_progress"]
    assert progress_events
    assert progress_events[0]["shipment_id"] == SID
    assert progress_events[0]["route_progress"] > 0
    assert progress_events[0]["location"] is not None
    assert progress_events[0]["door_state"] == "open"


def test_all_active_scenarios_raise_runtime_risk_score(tmp_path, monkeypatch):
    runtime, engine, _ = _runtime(tmp_path, monkeypatch)
    _tick(runtime, engine)
    baseline = runtime.get_risk_assessment(SID).risk_score

    for scenario_id in SCENARIOS:
        _apply_scenario(engine, scenario_id, duration=999)
    _tick(runtime, engine)

    assessment = runtime.get_risk_assessment(SID)
    scenario_factors = [
        factor for factor in assessment.contributing_factors
        if factor.category == "scenario"
    ]
    assert assessment.risk_score > baseline
    assert assessment.risk_score <= 1.0
    assert len(scenario_factors) == len(SCENARIOS)
    assert assessment.overall_risk == "critical"
