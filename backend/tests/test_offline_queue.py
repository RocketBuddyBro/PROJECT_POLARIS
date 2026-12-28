"""Phase 4: offline queue + reconnect reconciliation tests.

Covers signal-loss buffering, flush ordering on recovery, replay-detector
reconciliation (dedup/discard), the queue-status endpoint, and the
enriched /health payload.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.websocket import manager
from app.config import settings
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import ThermalModel
from app.db.storage import SQLiteStore
from app.main import app
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment
from app.runtime import RuntimeState

BASE_TIME = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
SHIPMENT_ID = "QUEUE-001"


def _shipment(shipment_id: str = SHIPMENT_ID) -> Shipment:
    return Shipment(
        shipment_id=shipment_id,
        cargo_type=CargoType.VACCINE,
        origin=Location(lat=13.0827, lon=80.2707, name="Chennai"),
        destination=Location(lat=12.9716, lon=77.5946, name="Bengaluru"),
        holdover_spec=HoldoverSpec(min_temp=2.0, max_temp=8.0, max_excursion_time=3600),
    )


def _reading(sequence_number: int, offset_seconds: float = 0.0) -> SensorReading:
    return SensorReading(
        reading_id=f"read-{sequence_number}",
        shipment_id=SHIPMENT_ID,
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        temperature=4.0,
        humidity=60.0,
        door_state=SensorDoorState.CLOSED,
        compressor_status=CompressorStatus.WORKING,
        location=Location(lat=13.0, lon=80.0),
        sequence_number=sequence_number,
    )


class _BroadcastRecorder:
    """Stand-in for manager.broadcast_telemetry capturing deliveries."""

    def __init__(self):
        self.calls: list[tuple[str, str, int | None]] = []

    async def __call__(self, shipment_id: str, reading: SensorReading) -> None:
        self.calls.append((shipment_id, reading.reading_id, reading.sequence_number))


def _runtime(tmp_path, monkeypatch, with_simulation: bool = True):
    store = SQLiteStore(f"sqlite:///{tmp_path / 'queue.db'}")
    engine = SimulationEngine(ThermalModel(), update_interval=0.05)
    runtime = RuntimeState(store=store, engine=engine)
    runtime.initialize()
    shipment = _shipment()
    runtime.create_shipment(shipment)
    if with_simulation:
        engine.start_simulation(shipment)
    recorder = _BroadcastRecorder()
    monkeypatch.setattr(manager, "broadcast_telemetry", recorder)
    return runtime, engine, recorder


def _set_signal_loss(engine, active: bool) -> None:
    """Toggle the connectivity flag the way a scenario would."""
    engine.simulations[SHIPMENT_ID].signal_loss = active


# ----------------------------------------------------------------------
# Buffering during signal loss
# ----------------------------------------------------------------------
def test_readings_queued_during_signal_loss(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    _set_signal_loss(engine, True)

    for seq in (1, 2, 3):
        asyncio.run(runtime.handle_telemetry(_reading(seq, offset_seconds=seq)))

    # Persisted (history complete) but NOT broadcast live.
    assert len(runtime.list_readings(SHIPMENT_ID)) == 3
    assert recorder.calls == []
    assert runtime.store.queue_depth(SHIPMENT_ID) == 3

    # Every queued reading is audited with the running depth.
    audit = [e for e in runtime.list_audit_entries(limit=100)
             if e.event_type == "telemetry_queued_offline"]
    assert len(audit) == 3
    assert [e.data["queue_depth"] for e in audit] == [1, 2, 3]


def test_no_queueing_when_signal_healthy(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)

    asyncio.run(runtime.handle_telemetry(_reading(1)))

    assert runtime.store.queue_depth(SHIPMENT_ID) == 0
    assert len(recorder.calls) == 1
    audit_types = {e.event_type for e in runtime.list_audit_entries(limit=100)}
    assert "telemetry_queued_offline" not in audit_types


# ----------------------------------------------------------------------
# Flush on reconnect
# ----------------------------------------------------------------------
def test_flush_on_recovery_in_sequence_order(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    _set_signal_loss(engine, True)
    for seq in (1, 2, 3):
        asyncio.run(runtime.handle_telemetry(_reading(seq, offset_seconds=seq)))
    assert runtime.store.queue_depth(SHIPMENT_ID) == 3

    # Connectivity restored; the next reading triggers the flush first.
    _set_signal_loss(engine, False)
    asyncio.run(runtime.handle_telemetry(_reading(4, offset_seconds=10)))

    # Queued readings flushed in sequence order, then the live reading.
    assert [call[2] for call in recorder.calls] == [1, 2, 3, 4]
    assert runtime.store.queue_depth(SHIPMENT_ID) == 0

    flush_audit = [e for e in runtime.list_audit_entries(limit=100)
                   if e.event_type == "telemetry_flushed"]
    assert len(flush_audit) == 1
    assert flush_audit[0].data["flushed_count"] == 3
    assert flush_audit[0].data["discarded_count"] == 0


def test_queue_survives_while_signal_still_lost(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    _set_signal_loss(engine, True)
    for seq in (1, 2):
        asyncio.run(runtime.handle_telemetry(_reading(seq, offset_seconds=seq)))

    # Another reading arrives while still down: no flush, just more queue.
    asyncio.run(runtime.handle_telemetry(_reading(3, offset_seconds=5)))

    assert runtime.store.queue_depth(SHIPMENT_ID) == 3
    assert recorder.calls == []
    assert not [e for e in runtime.list_audit_entries(limit=100)
                if e.event_type == "telemetry_flushed"]


def test_flush_reconciles_against_replay_detector(tmp_path, monkeypatch):
    runtime, engine, recorder = _runtime(tmp_path, monkeypatch)
    _set_signal_loss(engine, True)
    for seq in (1, 2, 3):
        asyncio.run(runtime.handle_telemetry(_reading(seq, offset_seconds=seq)))

    # Simulate a detector reset (e.g. server restart / dead session): the
    # buffered sequences are no longer known to have been accepted.
    runtime.replay_detector.reset(SHIPMENT_ID)
    _set_signal_loss(engine, False)
    asyncio.run(runtime.handle_telemetry(_reading(4, offset_seconds=10)))

    # Stale queue entries are discarded (not re-delivered); the live
    # reading still flows.
    assert [call[2] for call in recorder.calls] == [4]
    assert runtime.store.queue_depth(SHIPMENT_ID) == 0
    flush_audit = [e for e in runtime.list_audit_entries(limit=100)
                   if e.event_type == "telemetry_flushed"]
    assert flush_audit[0].data["flushed_count"] == 0
    assert flush_audit[0].data["discarded_count"] == 3


def test_duplicate_enqueue_is_idempotent(tmp_path):
    store = SQLiteStore(f"sqlite:///{tmp_path / 'idem.db'}")
    store.initialize()
    reading_data = _reading(1).model_dump(mode="json")

    store.enqueue_offline_reading(reading_data)
    store.enqueue_offline_reading(reading_data)

    assert store.queue_depth(SHIPMENT_ID) == 1


# ----------------------------------------------------------------------
# queue-status endpoint + health enrichment
# ----------------------------------------------------------------------
def test_queue_status_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'qs.db'}")

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment())

        # Empty queue shape.
        response = client.get(f"/api/shipments/{SHIPMENT_ID}/queue-status")
        assert response.status_code == 200
        body = response.json()
        assert body["shipment_id"] == SHIPMENT_ID
        assert body["queued_count"] == 0
        assert body["signal_loss_active"] is False
        assert body["oldest_queued_at"] is None
        assert body["newest_queued_at"] is None
        assert body["next_sequence_number"] is None

        # Buffer two readings directly through the store (deterministic:
        # no engine-loop interference), then re-check.
        runtime.store.enqueue_offline_reading(_reading(1).model_dump(mode="json"))
        runtime.store.enqueue_offline_reading(
            _reading(2, offset_seconds=5).model_dump(mode="json")
        )
        body = client.get(f"/api/shipments/{SHIPMENT_ID}/queue-status").json()
        assert body["queued_count"] == 2
        assert body["next_sequence_number"] == 1
        assert body["oldest_queued_at"] is not None
        assert body["newest_queued_at"] is not None
        assert body["total_queued_all_shipments"] >= 2

        # Unknown shipment → 404.
        assert client.get("/api/shipments/NOPE/queue-status").status_code == 404


def test_health_includes_queue_and_uptime(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'hlth.db'}")

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        # Base contract preserved.
        assert body["status"] == "healthy"
        assert body["version"] == "0.1.0"
        assert "timestamp" in body
        # Phase 4 additions.
        assert isinstance(body["uptime_seconds"], (int, float))
        assert body["queue_depth"] == 0
        assert isinstance(body["active_simulations"], int)
        assert isinstance(body["last_telemetry_age_seconds"], dict)
