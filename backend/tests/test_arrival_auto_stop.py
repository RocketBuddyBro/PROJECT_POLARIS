"""Auto-stop at arrival (audit #18).

A simulation that reaches the destination must retire itself instead of
emitting 100% telemetry forever: a zombie loop like that keeps writing
"arrived" readings into the store, keeps Stop as the only escape in the
UI, and makes every later page load render a completed journey before
Start.
"""

import asyncio

from app.api.websocket import ConnectionManager, manager
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import ThermalModel
from app.db.storage import SQLiteStore
from app.models.shipment import (
    CargoType,
    HoldoverSpec,
    Location,
    Shipment,
)
from app.runtime import RuntimeState


def _shipment() -> Shipment:
    return Shipment(
        shipment_id="TEST-ARRIVAL-001",
        cargo_type=CargoType.VACCINE,
        origin=Location(lat=13.0827, lon=80.2707, name="Chennai"),
        destination=Location(lat=12.9716, lon=77.5946, name="Bengaluru"),
        holdover_spec=HoldoverSpec(
            min_temp=2.0,
            max_temp=8.0,
            max_excursion_time=3600,
        ),
    )


def _engine() -> SimulationEngine:
    # Short ticks + high multiplier: the journey completes within a few
    # loop iterations instead of the ~10 hours a 1x demo run would need.
    engine = SimulationEngine(ThermalModel(), update_interval=0.01)
    engine.speed_multiplier = 1000.0
    return engine


def test_run_loop_stops_simulation_and_announces_arrival():
    engine = _engine()
    readings = []
    events = []
    engine.add_telemetry_callback(readings.append)
    engine.add_simulation_event_callback(events.append)
    shipment = _shipment()
    engine.start_simulation(shipment)
    state = engine.get_simulation(shipment.shipment_id)
    # One tick from the finish line.
    state.route_progress = 0.9999

    async def drive():
        task = asyncio.create_task(engine.run())
        try:
            for _ in range(400):
                await asyncio.sleep(0.005)
                if engine.get_simulation(shipment.shipment_id) is None:
                    break
        finally:
            engine.stop()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(drive())

    assert engine.get_simulation(shipment.shipment_id) is None
    assert shipment.shipment_id not in engine.active_scenarios
    assert readings, "the final arrival reading must still be emitted"
    assert readings[-1].route_progress == 1.0
    assert events, "listeners must hear about the auto-stop"
    assert events[-1]["event"] == "simulation_stopped"
    assert events[-1]["shipment_id"] == shipment.shipment_id
    assert events[-1]["reason"] == "arrival"


def test_simulation_keeps_running_before_the_destination():
    engine = _engine()
    readings = []
    engine.add_telemetry_callback(readings.append)
    shipment = _shipment()
    engine.start_simulation(shipment)

    async def drive():
        task = asyncio.create_task(engine.run())
        try:
            await asyncio.sleep(0.1)
        finally:
            engine.stop()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(drive())

    assert engine.get_simulation(shipment.shipment_id) is not None
    assert readings
    assert readings[-1].route_progress < 1.0


def test_broadcast_shipment_event_targets_only_that_shipment():
    class FakeSocket:
        def __init__(self):
            self.sent = []

        async def accept(self):
            pass

        async def send_json(self, message):
            self.sent.append(message)

    async def _run():
        connection_manager = ConnectionManager()
        vac, prd = FakeSocket(), FakeSocket()
        await connection_manager.connect_shipment(vac, "VAC-001")
        await connection_manager.connect_shipment(prd, "PRD-001")
        await connection_manager.broadcast_shipment_event(
            "VAC-001", {"type": "simulation_stopped"}
        )
        return vac, prd

    vac, prd = asyncio.run(_run())
    assert vac.sent == [{"type": "simulation_stopped"}]
    assert prd.sent == []


def test_handle_simulation_stopped_broadcasts_on_shipment_channel(tmp_path, monkeypatch):
    store = SQLiteStore(f"sqlite:///{tmp_path / 'arrival-stop.db'}")
    runtime = RuntimeState(store=store, engine=SimulationEngine(ThermalModel()))
    runtime.initialize()

    sent = []

    async def fake_broadcast(shipment_id, message):
        sent.append((shipment_id, message))

    monkeypatch.setattr(manager, "broadcast_shipment_event", fake_broadcast)
    event = {
        "event": "simulation_stopped",
        "shipment_id": "TEST-001",
        "reason": "arrival",
        "timestamp": "2026-12-29T09:00:00",
    }

    asyncio.run(runtime.handle_simulation_stopped(event))

    assert sent == [(
        "TEST-001",
        {"type": "simulation_stopped", "data": event, "timestamp": "2026-12-29T09:00:00"},
    )]
