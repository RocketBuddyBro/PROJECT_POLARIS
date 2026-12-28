"""Phase 4: demo hardening tests.

Covers the extra demo shipment seeding (additive data file), the
DEMO_MODE-gated destructive reset, and the admin role requirement when
auth is enabled.
"""

import asyncio
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.auth.tokens import create_access_token
from app.main import app
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment


def _auth(role: str) -> dict:
    token, _ = create_access_token(
        subject=role, role=role, secret_key=settings.jwt_secret, ttl_seconds=3600
    )
    return {"Authorization": f"Bearer {token}"}


def _reading(shipment_id: str, sequence_number: int = 1) -> SensorReading:
    return SensorReading(
        reading_id=f"read-{shipment_id}-{sequence_number}",
        shipment_id=shipment_id,
        timestamp=datetime(2026, 12, 28, 12, 0, 0),
        temperature=4.0,
        humidity=60.0,
        door_state=SensorDoorState.CLOSED,
        compressor_status=CompressorStatus.WORKING,
        location=Location(lat=13.0, lon=80.0),
        sequence_number=sequence_number,
    )


# ----------------------------------------------------------------------
# Seeding
# ----------------------------------------------------------------------
def test_demo_shipments_include_extra_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'seed.db'}")

    with TestClient(app) as client:
        shipments = client.get("/api/shipments").json()
        ids = {s["shipment_id"] for s in shipments}

        # Original seed file is untouched and still loaded...
        assert "VAC-CHN-BLR-001" in ids
        # ...plus the new additive produce shipment (multi-cargo demo).
        assert "PRD-MUM-DEL-002" in ids

        produce = next(s for s in shipments if s["shipment_id"] == "PRD-MUM-DEL-002")
        assert produce["cargo_type"] == "produce"
        assert len(produce["route"]) == 3  # Mumbai → Indore → Delhi
        # Holdover spec aligned with the produce cargo profile.
        assert produce["holdover_spec"]["min_temp"] == 4.0
        assert produce["holdover_spec"]["max_temp"] == 12.0


# ----------------------------------------------------------------------
# Reset gating
# ----------------------------------------------------------------------
def test_demo_reset_requires_demo_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'gate.db'}")
    monkeypatch.setattr(settings, "demo_mode", False)

    with TestClient(app) as client:
        response = client.post("/api/demo/reset")
        assert response.status_code == 403
        assert "DEMO_MODE" in response.json()["detail"]


def test_demo_reset_restores_pristine_state(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'reset.db'}")
    monkeypatch.setattr(settings, "demo_mode", True)

    with TestClient(app) as client:
        runtime = app.state.runtime

        # Dirt: a custom shipment, telemetry, and queued readings.
        runtime.create_shipment(
            Shipment(
                shipment_id="CUSTOM-XYZ",
                cargo_type=CargoType.DAIRY,
                origin=Location(lat=12.97, lon=77.59),
                destination=Location(lat=13.08, lon=80.27),
                holdover_spec=HoldoverSpec(
                    min_temp=0.0, max_temp=6.0, max_excursion_time=3600
                ),
            )
        )
        asyncio.run(runtime.handle_telemetry(_reading("VAC-CHN-BLR-001")))
        runtime.store.enqueue_offline_reading(_reading("VAC-CHN-BLR-001").model_dump(mode="json"))
        assert runtime.store.queue_depth() == 1

        response = client.post("/api/demo/reset")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "reset"
        assert body["shipments_seeded"] == 2  # base + extra demo files
        assert set(body["cleared"]) == {
            "readings", "alerts", "audit_entries", "offline_queue", "shipments",
        }

        # Custom shipment gone; demo shipments re-seeded.
        ids = {s["shipment_id"] for s in client.get("/api/shipments").json()}
        assert ids == {"VAC-CHN-BLR-001", "PRD-MUM-DEL-002"}

        # Telemetry and queue wiped.
        history = client.get("/api/shipments/VAC-CHN-BLR-001/history").json()
        assert history["readings"] == []
        assert runtime.store.queue_depth() == 0

        # Fresh audit chain (single demo_reset entry) still verifies.
        verification = client.get("/api/audit/verify").json()
        assert verification["valid"] is True


def test_demo_reset_requires_admin_when_auth_enabled(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'admin.db'}")
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "auth_enabled", True)

    with TestClient(app) as client:
        # No token → 401.
        assert client.post("/api/demo/reset").status_code == 401
        # Viewer → 403.
        assert client.post(
            "/api/demo/reset", headers=_auth("viewer")
        ).status_code == 403
        # Operator → 403 (reset is admin-only even above operator).
        assert client.post(
            "/api/demo/reset", headers=_auth("operator")
        ).status_code == 403
        # Admin → allowed.
        assert client.post(
            "/api/demo/reset", headers=_auth("admin")
        ).status_code == 200
