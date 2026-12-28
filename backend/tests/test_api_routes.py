"""Integration tests for the FastAPI control routes."""

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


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
