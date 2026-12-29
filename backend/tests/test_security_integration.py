"""Integration tests: the full security pipeline inside RuntimeState.

Covers signing at the relay boundary, replay rejection, sequence-gap
auditing, and the core tamper invariant: a VALID HMAC signature that is
still flagged untrusted because it contradicts physics.

Also exercises the Phase 3 REST endpoints with mocked external feeds.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.security.signing import TelemetrySigner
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

BASE_TIME = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)


def _shipment(shipment_id: str = "SEC-001") -> Shipment:
    return Shipment(
        shipment_id=shipment_id,
        cargo_type=CargoType.VACCINE,
        origin=Location(lat=13.0827, lon=80.2707, name="Chennai"),
        destination=Location(lat=12.9716, lon=77.5946, name="Bengaluru"),
        holdover_spec=HoldoverSpec(min_temp=2.0, max_temp=8.0, max_excursion_time=3600),
    )


def _reading(
    shipment_id: str,
    temp: float,
    offset_seconds: float,
    sequence_number: int,
    reading_id: str | None = None,
    compressor: str = "failed",
) -> SensorReading:
    return SensorReading(
        reading_id=reading_id or f"read-{shipment_id}-{sequence_number}",
        shipment_id=shipment_id,
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        temperature=temp,
        humidity=60.0,
        door_state=SensorDoorState.CLOSED,
        compressor_status=CompressorStatus(compressor),
        location=Location(lat=13.0, lon=80.0),
        sequence_number=sequence_number,
    )


def _runtime(tmp_path) -> RuntimeState:
    store = SQLiteStore(f"sqlite:///{tmp_path / 'sec.db'}")
    runtime = RuntimeState(store=store, engine=SimulationEngine(ThermalModel()))
    runtime.initialize()
    runtime.create_shipment(_shipment())
    return runtime


# ----------------------------------------------------------------------
# Signing at the relay boundary
# ----------------------------------------------------------------------
def test_runtime_signs_outgoing_telemetry(tmp_path):
    runtime = _runtime(tmp_path)
    reading = _reading("SEC-001", 4.0, 0, sequence_number=1)

    asyncio.run(runtime.handle_telemetry(reading))

    assert reading.signature is not None
    stored = runtime.list_readings("SEC-001")[0]
    assert stored.signature == reading.signature

    # Signature verifies against the canonical payload.
    signer = TelemetrySigner(secret_key=settings.hmac_secret)
    payload = RuntimeState._telemetry_payload(reading)
    assert signer.verify_telemetry(payload, reading.signature) is True

    # Tampering with the payload invalidates it.
    tampered = dict(payload)
    tampered["temperature"] = 25.0
    assert signer.verify_telemetry(tampered, reading.signature) is False


def test_runtime_computes_trust_for_unsigned_input(tmp_path):
    runtime = _runtime(tmp_path)
    reading = _reading("SEC-001", 4.0, 0, sequence_number=1)
    assert reading.trust_score is None

    asyncio.run(runtime.handle_telemetry(reading))

    # Pipeline computes and attaches a trust score.
    assert reading.trust_score is not None
    assert 0 <= reading.trust_score <= 100


# ----------------------------------------------------------------------
# Replay detection
# ----------------------------------------------------------------------
def test_duplicate_sequence_rejected(tmp_path):
    runtime = _runtime(tmp_path)
    first = _reading("SEC-001", 4.0, 0, sequence_number=1, reading_id="r-first")
    asyncio.run(runtime.handle_telemetry(first))
    assert len(runtime.list_readings("SEC-001")) == 1

    # Attacker replays the same sequence number with a new reading_id.
    replay = _reading("SEC-001", 4.0, 10, sequence_number=1, reading_id="r-replay")
    asyncio.run(runtime.handle_telemetry(replay))

    # Rejected message is never persisted.
    assert len(runtime.list_readings("SEC-001")) == 1
    audit_types = {e.event_type for e in runtime.list_audit_entries(limit=100)}
    assert "telemetry_rejected_replay" in audit_types


def test_old_timestamp_rejected(tmp_path):
    runtime = _runtime(tmp_path)
    first = _reading("SEC-001", 4.0, 100, sequence_number=5, reading_id="r-new")
    asyncio.run(runtime.handle_telemetry(first))

    stale = _reading("SEC-001", 4.0, 0, sequence_number=6, reading_id="r-stale")
    asyncio.run(runtime.handle_telemetry(stale))

    assert len(runtime.list_readings("SEC-001")) == 1


def test_sequence_gap_audited_but_accepted(tmp_path):
    runtime = _runtime(tmp_path)
    asyncio.run(runtime.handle_telemetry(_reading("SEC-001", 4.0, 0, sequence_number=1)))
    asyncio.run(
        runtime.handle_telemetry(_reading("SEC-001", 4.1, 60, sequence_number=15))
    )

    # Gap of 13 > threshold 10 → flagged, message still accepted.
    assert len(runtime.list_readings("SEC-001")) == 2
    audit_types = [e.event_type for e in runtime.list_audit_entries(limit=100)]
    assert "telemetry_sequence_gap" in audit_types


# ----------------------------------------------------------------------
# The tamper invariant: valid HMAC + physics contradiction → untrusted
# ----------------------------------------------------------------------
def test_valid_hmac_but_physics_contradiction_is_flagged(tmp_path):
    runtime = _runtime(tmp_path)

    # Physics-consistent warming history (compressor failed, hot ambient).
    asyncio.run(runtime.handle_telemetry(_reading("SEC-001", 4.0, 0, 1)))
    asyncio.run(runtime.handle_telemetry(_reading("SEC-001", 6.2, 60, 2)))
    asyncio.run(runtime.handle_telemetry(_reading("SEC-001", 8.4, 120, 3)))

    # Tampered reading: claims "safe" 4.0°C while physics projects ~10.3°C.
    tampered = _reading("SEC-001", 4.0, 180, 4, reading_id="read-tamper")
    asyncio.run(runtime.handle_telemetry(tampered))

    # The runtime signed it — the signature is VALID.
    assert tampered.signature is not None
    signer = TelemetrySigner(secret_key=settings.hmac_secret)
    assert signer.verify_telemetry(RuntimeState._telemetry_payload(tampered), tampered.signature)

    # ...yet it is flagged as tamper/untrusted because of physics.
    alerts = runtime.list_alerts("SEC-001")
    tamper_alerts = [a for a in alerts if a.type.value == "tamper_detected"]
    assert tamper_alerts, f"expected tamper_detected alert, got {[a.type.value for a in alerts]}"
    alert = tamper_alerts[0]
    assert alert.severity.value == "critical"
    assert alert.evidence["hmac_valid"] is True  # valid signature, still flagged
    anomaly_types = {a["type"] for a in alert.evidence.get("anomalies", [])}
    assert "physics_contradiction" in anomaly_types

    # The reading itself carries the (low) computed trust score context via
    # the stored assessment.
    assessment = runtime.get_risk_assessment("SEC-001")
    assert assessment is not None
    assert assessment.trust is not None
    assert assessment.trust.level == "untrusted"


def test_physics_consistent_readings_not_flagged_as_tamper(tmp_path):
    runtime = _runtime(tmp_path)
    # Compressor working, in-range readings: no tamper alert expected.
    for i, (temp, offset) in enumerate([(4.0, 0), (3.97, 60), (3.95, 120)]):
        asyncio.run(
            runtime.handle_telemetry(
                _reading("SEC-001", temp, offset, sequence_number=i + 1, compressor="working")
            )
        )
    alerts = runtime.list_alerts("SEC-001")
    assert not [a for a in alerts if a.type.value == "tamper_detected"]


# ----------------------------------------------------------------------
# REST endpoints
# ----------------------------------------------------------------------
WEATHER_PAYLOAD = {
    "hourly": {
        "time": ["2026-12-28T09:00", "2026-12-28T10:00"],
        "temperature_2m": [28.0, 30.0],
        "relative_humidity_2m": [60, 55],
        "precipitation": [0.0, 0.0],
        "wind_speed_10m": [10.0, 12.0],
        "weather_code": [1, 2],
        "shortwave_radiation": [100.0, 400.0],
    }
}


def _mock_async_client(payload):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_risk_and_recommendation_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'api.db'}")

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment("API-001"))

        # Unknown shipment → 404.
        assert client.get("/api/shipments/NOPE/risk").status_code == 404
        assert client.get("/api/shipments/NOPE/recommendations").status_code == 404

        # Known shipment, no telemetry yet → explicit idle state (200),
        # not a 404: the dashboard polls these before the first tick.
        risk_idle = client.get("/api/shipments/API-001/risk")
        assert risk_idle.status_code == 200
        assert risk_idle.json()["status"] == "idle"
        recs_idle = client.get("/api/shipments/API-001/recommendations")
        assert recs_idle.status_code == 200
        assert recs_idle.json()["status"] == "idle"

        # Process one telemetry reading.
        asyncio.run(
            runtime.handle_telemetry(_reading("API-001", 4.0, 0, sequence_number=1))
        )

        risk = client.get("/api/shipments/API-001/risk")
        assert risk.status_code == 200
        body = risk.json()
        assert body["overall_risk"] in ("low", "medium", "high", "critical")
        assert isinstance(body["contributing_factors"], list)
        assert body["contributing_factors"]

        recs = client.get("/api/shipments/API-001/recommendations")
        assert recs.status_code == 200
        rec_body = recs.json()
        assert "[evidence:" in rec_body["recommended_action"]
        assert rec_body["cited_evidence"]


def test_environmental_route_endpoint_with_mocked_feeds(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'api-env.db'}")

    from app.core.external.space_weather import SpaceWeatherClient
    from app.core.external.weather import WeatherClient

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment("API-ENV"))

        # Replace live clients with mocked-transport clients (no internet).
        app.state.weather_client = WeatherClient(client=_mock_async_client(WEATHER_PAYLOAD))
        app.state.space_weather_client = SpaceWeatherClient(client=_mock_async_client([]))

        response = client.get("/api/environmental/route/API-ENV")
        assert response.status_code == 200
        body = response.json()
        assert body["shipment_id"] == "API-ENV"
        assert body["weather"]["source"] == "live"
        assert body["space_weather"]["data"]["risk_level"] == "minimal"
        assert body["environmental_risk"]["level"] in (
            "low",
            "medium",
            "high",
            "critical",
        )
        assert len(body["route"]) == 2  # origin + destination fallback

        # Unknown shipment → 404.
        assert client.get("/api/environmental/route/NOPE").status_code == 404