"""Idle-state contract for the polled intelligence endpoints.

The dashboard polls GET /risk and /recommendations every few seconds.
Before the first telemetry tick that is a perfectly normal state — but
answering 404 flooded the backend logs (and any judge's devtools) with
errors. Both endpoints now answer 200 with an explicit
``{"status": "idle", ...}`` payload until the first assessment exists.
Unknown shipments still 404.
"""

import asyncio
from datetime import datetime

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)

SHIPMENT_ID = "VAC-CHN-BLR-001"


def test_risk_and_recommendations_idle_before_first_tick(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'idle.db'}",
    )

    with TestClient(app) as client:
        risk = client.get(f"/api/shipments/{SHIPMENT_ID}/risk")
        assert risk.status_code == 200
        body = risk.json()
        assert body["status"] == "idle"
        assert body["shipment_id"] == SHIPMENT_ID
        assert "detail" in body

        recommendations = client.get(
            f"/api/shipments/{SHIPMENT_ID}/recommendations"
        )
        assert recommendations.status_code == 200
        assert recommendations.json()["status"] == "idle"


def test_idle_state_replaced_by_assessment_after_first_reading(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'idle-after.db'}",
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        shipment = runtime.get_shipment(SHIPMENT_ID)
        reading = SensorReading(
            reading_id="read-idle-1",
            shipment_id=SHIPMENT_ID,
            timestamp=datetime.utcnow(),
            temperature=5.0,
            humidity=65.0,
            door_state=SensorDoorState.CLOSED,
            compressor_status=CompressorStatus.WORKING,
            location=shipment.origin,
            sequence_number=1,
        )
        asyncio.run(runtime.handle_telemetry(reading))

        risk = client.get(f"/api/shipments/{SHIPMENT_ID}/risk")
        assert risk.status_code == 200
        body = risk.json()
        assert body.get("status") != "idle"
        assert "overall_risk" in body

        recommendations = client.get(
            f"/api/shipments/{SHIPMENT_ID}/recommendations"
        )
        assert recommendations.status_code == 200
        assert "recommended_action" in recommendations.json()


def test_unknown_shipment_still_404s(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_url",
        f"sqlite:///{tmp_path / 'idle-404.db'}",
    )

    with TestClient(app) as client:
        assert client.get("/api/shipments/NOPE/risk").status_code == 404
        assert (
            client.get("/api/shipments/NOPE/recommendations").status_code == 404
        )
