"""Integration tests for the FastAPI control routes."""

import asyncio
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models.sensor import SensorReading


def test_control_routes_start_simulation_and_trigger_scenario(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'api.db'}",
    )

    with TestClient(app) as client:
        shipments = client.get("/api/shipments")
        assert shipments.status_code == 200
        # The seeded demo shipment must be available (membership, not
        # position: the seed set is additive — Phase 4 adds a second
        # demo shipment via data/demo_shipments_extra.json).
        shipment_ids = {s["shipment_id"] for s in shipments.json()}
        assert "VAC-CHN-BLR-001" in shipment_ids

        started = client.post(
            "/api/simulation/start",
            params={"shipment_id": "VAC-CHN-BLR-001"},
        )
        assert started.status_code == 200
        assert started.json()["status"] == "started"

        scenario = client.post(
            "/api/simulation/scenario",
            json={
                "shipment_id": "VAC-CHN-BLR-001",
                "scenario_id": "compressor_failure",
            },
        )
        assert scenario.status_code == 200
        assert scenario.json()["status"] == "triggered"

        audit = client.get("/api/audit/verify")
        assert audit.status_code == 200
        assert audit.json()["valid"] is True


def test_restarting_simulation_continues_telemetry_sequence(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'restart-sequence.db'}",
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        shipment_id = "VAC-CHN-BLR-001"
        shipment = runtime.get_shipment(shipment_id)
        previous = SensorReading(
            reading_id="read-before-restart",
            shipment_id=shipment_id,
            timestamp=datetime.utcnow() - timedelta(seconds=5),
            temperature=5.0,
            humidity=65.0,
            location=shipment.origin,
            sequence_number=368,
        )
        asyncio.run(runtime.handle_telemetry(previous))

        started = client.post(
            "/api/simulation/start",
            params={"shipment_id": shipment_id},
        )

        assert started.status_code == 200
        state = runtime.engine.get_simulation(shipment_id)
        assert state.sequence_number == 368

        runtime.engine._update_simulation(state)
        resumed = runtime.engine.generate_telemetry(state)
        asyncio.run(runtime.handle_telemetry(resumed))

        assert resumed.sequence_number == 369
        assert runtime.replay_detector.is_sequence_accepted(shipment_id, 369)
        assert runtime.list_readings(shipment_id, limit=1)[0].sequence_number == 369


def test_restart_of_running_simulation_preserves_journey(tmp_path, monkeypatch):
    """Double-Start / page refresh must not teleport the truck to origin.

    The sequence-reseed fix stopped replay rejection on restart, but the
    engine still rebuilt the state from scratch: route_progress snapped
    back to 0.0 and the location to the origin mid-journey. Start is now
    idempotent while a simulation is live; a stop-then-start is a fresh
    run again.
    """
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'restart-teleport.db'}",
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        shipment_id = "VAC-CHN-BLR-001"

        first = client.post(
            "/api/simulation/start",
            params={"shipment_id": shipment_id},
        )
        assert first.status_code == 200
        assert first.json()["status"] == "started"

        state = runtime.engine.get_simulation(shipment_id)
        for _ in range(3):
            runtime.engine._update_simulation(state)
        progress_before = state.route_progress
        assert progress_before > 0.0
        location_before = state.location
        sequence_before = state.sequence_number

        second = client.post(
            "/api/simulation/start",
            params={"shipment_id": shipment_id},
        )
        assert second.status_code == 200
        assert second.json()["status"] == "already_running"

        preserved = runtime.engine.get_simulation(shipment_id)
        assert preserved is state
        assert preserved.route_progress == progress_before
        assert preserved.location == location_before
        assert preserved.sequence_number == sequence_before

        # After a stop, Start is a genuinely fresh run again.
        stopped = client.post(
            "/api/simulation/stop",
            params={"shipment_id": shipment_id},
        )
        assert stopped.status_code == 200
        third = client.post(
            "/api/simulation/start",
            params={"shipment_id": shipment_id},
        )
        assert third.json()["status"] == "started"
        fresh = runtime.engine.get_simulation(shipment_id)
        assert fresh is not state
        assert fresh.route_progress == 0.0


def test_demo_fast_forward_moves_active_simulation_to_destination(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'fast-forward.db'}",
    )
    monkeypatch.setattr(settings, "demo_mode", True)

    with TestClient(app) as client:
        shipment_id = "VAC-CHN-BLR-001"
        not_started = client.post(
            "/api/simulation/fast-forward",
            params={"shipment_id": shipment_id},
        )
        assert not_started.status_code == 409

        started = client.post(
            "/api/simulation/start",
            params={"shipment_id": shipment_id},
        )
        assert started.status_code == 200

        result = client.post(
            "/api/simulation/fast-forward",
            params={"shipment_id": shipment_id},
        )
        assert result.status_code == 200
        assert result.json()["route_progress"] == 1.0

        state = app.state.runtime.engine.get_simulation(shipment_id)
        destination = app.state.runtime.get_shipment(shipment_id).destination
        assert state.route_progress == 1.0
        assert state.location.lat == destination.lat
        assert state.location.lon == destination.lon


def test_demo_fast_forward_is_disabled_outside_demo_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'fast-forward-disabled.db'}",
    )
    monkeypatch.setattr(settings, "demo_mode", False)

    with TestClient(app) as client:
        result = client.post(
            "/api/simulation/fast-forward",
            params={"shipment_id": "VAC-CHN-BLR-001"},
        )

    assert result.status_code == 403
    assert result.json()["detail"] == "Fast-forward requires DEMO_MODE=true"


def test_scenario_before_start_returns_409_not_500(tmp_path, monkeypatch):
    """A scenario with no live simulation is a conflict, not a server error.

    The engine raises ValueError when the shipment has no running state;
    the route must translate that into 409 instead of an unhandled 500.
    """
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'scenario-409.db'}",
    )

    with TestClient(app) as client:
        result = client.post(
            "/api/simulation/scenario",
            json={
                "shipment_id": "VAC-CHN-BLR-001",
                "scenario_id": "compressor_failure",
            },
        )

    assert result.status_code == 409
    assert "Simulation not found" in result.json()["detail"]


def test_demo_reset_restores_the_journey_speed_multiplier(tmp_path, monkeypatch):
    """Reset stops simulations AND restores the default 1x demo speed."""
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'reset-speed.db'}",
    )
    monkeypatch.setattr(settings, "demo_mode", True)

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.engine.speed_multiplier = 50.0
        result = client.post("/api/demo/reset")
        assert result.status_code == 200
        assert runtime.engine.speed_multiplier == 1.0


def test_simulation_status_reports_running_signal_loss_and_404(tmp_path, monkeypatch):
    """GET /api/simulation/status exposes live state across reloads and dead zones."""
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'status.db'}",
    )

    with TestClient(app) as client:
        # Unknown shipment -> 404
        assert client.get("/api/simulation/status?shipment_id=NOPE").status_code == 404

        # Seeded but stopped
        stopped = client.get("/api/simulation/status?shipment_id=VAC-CHN-BLR-001")
        assert stopped.status_code == 200
        body = stopped.json()
        assert body["running"] is False
        assert body["signal_loss_active"] is False
        assert body["speed_multiplier"] == 1.0

        # Start and activate signal_loss
        assert client.post("/api/simulation/start?shipment_id=VAC-CHN-BLR-001").status_code == 200
        state = app.state.runtime.engine.get_simulation("VAC-CHN-BLR-001")
        state.signal_loss = True
        app.state.runtime.engine.speed_multiplier = 25.0

        running = client.get("/api/simulation/status?shipment_id=VAC-CHN-BLR-001")
        assert running.status_code == 200
        data = running.json()
        assert data["running"] is True
        assert data["signal_loss_active"] is True
        assert data["speed_multiplier"] == 25.0
        assert client.post("/api/simulation/stop?shipment_id=VAC-CHN-BLR-001").status_code == 200
