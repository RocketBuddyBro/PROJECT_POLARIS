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
