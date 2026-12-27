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
        assert shipments.json()[0]["shipment_id"] == "VAC-CHN-BLR-001"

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
