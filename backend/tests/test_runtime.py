"""Tests for runtime persistence, alerting, and audit verification."""

import asyncio
from datetime import datetime

from app.runtime import RuntimeState
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import ThermalModel
from app.db.storage import SQLiteStore
from app.models.sensor import SensorReading
from app.models.shipment import (
    CargoType,
    HoldoverSpec,
    Location,
    Shipment,
)


def _shipment() -> Shipment:
    return Shipment(
        shipment_id="TEST-001",
        cargo_type=CargoType.VACCINE,
        origin=Location(lat=13.0827, lon=80.2707, name="Chennai"),
        destination=Location(lat=12.9716, lon=77.5946, name="Bengaluru"),
        holdover_spec=HoldoverSpec(
            min_temp=2.0,
            max_temp=8.0,
            max_excursion_time=3600,
        ),
    )


def _reading(trust_score: int) -> SensorReading:
    return SensorReading(
        reading_id=f"read-{trust_score}",
        shipment_id="TEST-001",
        timestamp=datetime.utcnow(),
        temperature=4.0,
        humidity=65.0,
        location=Location(lat=13.0827, lon=80.2707),
        trust_score=trust_score,
        sequence_number=1,
    )


def _runtime(tmp_path) -> RuntimeState:
    store = SQLiteStore(f"sqlite:///{tmp_path / 'polaris.db'}")
    runtime = RuntimeState(store=store, engine=SimulationEngine(ThermalModel()))
    runtime.initialize()
    runtime.create_shipment(_shipment())
    return runtime


def test_runtime_persists_history_and_verifies_audit(tmp_path):
    runtime = _runtime(tmp_path)

    asyncio.run(runtime.handle_telemetry(_reading(trust_score=100)))

    assert len(runtime.list_readings("TEST-001")) == 1
    assert runtime.verify_audit_chain().valid is True


def test_runtime_generates_tamper_alert(tmp_path):
    runtime = _runtime(tmp_path)

    reading = _reading(trust_score=20)
    asyncio.run(runtime.handle_telemetry(reading))

    alerts = runtime.list_alerts("TEST-001")
    assert len(alerts) == 1
    assert alerts[0].type.value == "tamper_detected"
    assert alerts[0].incident_location == reading.location
