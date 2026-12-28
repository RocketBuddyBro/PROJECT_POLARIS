"""WebSocket integration tests: message-shape compatibility + signed telemetry.

Verifies the Phase 3 wiring preserves the documented WebSocket contract
(``{type, data, timestamp}``) while adding the optional signed-telemetry
fields, and that alerts reach the alert stream.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.security.signing import TelemetrySigner
from app.main import app

SIGNED_EXCLUDED = {"signature", "trust_score"}


def _verify_stream_signature(data: dict) -> bool:
    """Verify a sensor_update payload's HMAC over the canonical fields."""
    payload = {k: v for k, v in data.items() if k not in SIGNED_EXCLUDED}
    signer = TelemetrySigner(secret_key=settings.hmac_secret)
    return signer.verify_telemetry(payload, data.get("signature", ""))


def test_shipment_websocket_streams_signed_telemetry(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'ws.db'}"
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/shipments/VAC-CHN-BLR-001") as ws:
            started = client.post(
                "/api/simulation/start",
                params={"shipment_id": "VAC-CHN-BLR-001"},
            )
            assert started.status_code == 200

            sequences = []
            for _ in range(3):
                message = ws.receive_json()

                # Documented envelope shape is preserved.
                assert set(message.keys()) == {"type", "data", "timestamp"}
                assert message["type"] == "sensor_update"

                data = message["data"]
                # Existing reading fields intact (backward compatible).
                for field in (
                    "reading_id",
                    "shipment_id",
                    "timestamp",
                    "temperature",
                    "humidity",
                    "door_state",
                    "compressor_status",
                    "location",
                    "sequence_number",
                ):
                    assert field in data, f"missing field {field}"

                # Phase 3 optional fields present on relayed telemetry.
                assert data["signature"], "telemetry must be HMAC-signed"
                assert data["trust_score"] is not None
                assert _verify_stream_signature(data), "stream signature must verify"

                sequences.append(data["sequence_number"])

            # Sequence numbers must be monotonically increasing.
            assert sequences == sorted(sequences)


def test_alerts_websocket_receives_tamper_alert(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'ws-alerts.db'}"
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/alerts") as ws:
            started = client.post(
                "/api/simulation/start",
                params={"shipment_id": "VAC-CHN-BLR-001"},
            )
            assert started.status_code == 200

            triggered = client.post(
                "/api/simulation/scenario",
                json={
                    "shipment_id": "VAC-CHN-BLR-001",
                    "scenario_id": "sensor_tamper",
                },
            )
            assert triggered.status_code == 200

            # Drain the alert stream until the tamper alert arrives
            # (the engine ticks every ~2 s; cap attempts to stay bounded).
            tamper_alert = None
            for _ in range(15):
                message = ws.receive_json()
                assert set(message.keys()) == {"type", "data", "timestamp"}
                assert message["type"] == "new_alert"
                if message["data"]["type"] == "tamper_detected":
                    tamper_alert = message["data"]
                    break

            assert tamper_alert is not None, "no tamper_detected alert on WS stream"
            assert tamper_alert["severity"] == "critical"
            # Alert model shape preserved.
            for field in (
                "alert_id",
                "shipment_id",
                "type",
                "severity",
                "message",
                "timestamp",
            ):
                assert field in tamper_alert