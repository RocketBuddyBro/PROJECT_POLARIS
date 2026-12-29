"""Phase 4: rerouting intelligence tests.

Covers the reroute-options endpoint (mocked OSRM — no internet), the
graceful great-circle fallback when OSRM is unreachable, and the
engine's reroute decision point at elevated risk.
"""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.external.routing import RoutingClient
from app.core.intelligence.engine import POLARISIntelligenceEngine
from app.main import app
from app.models.sensor import (
    CompressorStatus,
    DoorState as SensorDoorState,
    SensorReading,
)
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment

# Chennai → Bengaluru (matches the demo shipment).
ORIGIN = Location(lat=13.0827, lon=80.2707, name="Chennai Cold Depot")
DESTINATION = Location(lat=12.9716, lon=77.5946, name="Bengaluru Cold Depot")


def _shipment(shipment_id: str = "REROTE-001") -> Shipment:
    return Shipment(
        shipment_id=shipment_id,
        cargo_type=CargoType.VACCINE,
        origin=ORIGIN,
        destination=DESTINATION,
        holdover_spec=HoldoverSpec(min_temp=2.0, max_temp=8.0, max_excursion_time=3600),
    )


def _osrm_routes_payload() -> dict:
    """OSRM-style response: primary + two alternatives."""
    return {
        "routes": [
            {
                "distance": 100000.0,  # 100 km
                "duration": 5400.0,  # 90 min
                "geometry": {"coordinates": [[80.27, 13.08], [78.9, 13.0], [77.59, 12.97]]},
            },
            {
                "distance": 120000.0,  # +20 km
                "duration": 6600.0,  # +20 min
                "geometry": {"coordinates": [[80.27, 13.08], [79.0, 13.5], [77.59, 12.97]]},
            },
            {
                "distance": 95000.0,  # -5 km
                "duration": 7200.0,  # +30 min
                "geometry": {"coordinates": [[80.27, 13.08], [78.0, 12.5], [77.59, 12.97]]},
            },
        ]
    }


def _mock_routing_client(payload=None, fail: bool = False) -> RoutingClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            raise httpx.ConnectError("OSRM unreachable")
        return httpx.Response(200, json=payload)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return RoutingClient(client=client)


# ----------------------------------------------------------------------
# Endpoint: mocked OSRM
# ----------------------------------------------------------------------
def test_reroute_options_with_mocked_osrm(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'reroute.db'}")

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment())
        app.state.routing_client = _mock_routing_client(_osrm_routes_payload())

        response = client.get("/api/shipments/REROTE-001/reroute-options")
        assert response.status_code == 200
        body = response.json()

        assert body["shipment_id"] == "REROTE-001"
        assert body["origin"]["name"] == "Chennai Cold Depot"

        current = body["current_route"]
        assert current["distance_km"] == 100.0
        assert current["duration_min"] == 90.0
        assert current["coordinates"]  # GeoJSON [lon, lat] pairs for the map

        alts = body["alternatives"]
        assert len(alts) == 2
        assert alts[0]["index"] == 1
        assert alts[0]["distance_delta_km"] == 20.0
        assert alts[0]["duration_delta_min"] == 20.0
        assert alts[1]["distance_delta_km"] == -5.0
        assert alts[1]["duration_delta_min"] == 30.0

        assert body["provenance"]["source"] == "live"
        assert body["provenance"]["is_stale"] is False

        # Unknown shipment → 404.
        assert client.get("/api/shipments/NOPE/reroute-options").status_code == 404

        # Query parameter is clamped to the documented maximum.
        clamped = client.get(
            "/api/shipments/REROTE-001/reroute-options", params={"max_alternatives": 99}
        )
        assert clamped.json()["max_alternatives_requested"] == 5


def test_reroute_options_graceful_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'reroute-fb.db'}")

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment("REROTE-FB"))
        app.state.routing_client = _mock_routing_client(fail=True)

        response = client.get("/api/shipments/REROTE-FB/reroute-options")
        # Never raises on network failure.
        assert response.status_code == 200
        body = response.json()

        assert body["provenance"]["source"] == "fallback"
        assert body["provenance"]["is_stale"] is True
        assert "OSRM unavailable" in body["provenance"]["error"]
        # Straight-line great-circle estimate is still usable.
        assert body["current_route"]["distance_km"] > 0
        assert body["alternatives"] == []


def test_reroute_options_without_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'reroute-nc.db'}")

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment("REROTE-NC"))
        del app.state.routing_client

        response = client.get("/api/shipments/REROTE-NC/reroute-options")
        assert response.status_code == 503


# ----------------------------------------------------------------------
# Engine: reroute decision point at elevated risk
# ----------------------------------------------------------------------
def _reading(temp: float = 4.0) -> SensorReading:
    from datetime import datetime

    return SensorReading(
        reading_id="read-reroute",
        shipment_id="REROTE-001",
        timestamp=datetime(2026, 12, 28, 12, 0, 0),
        temperature=temp,
        humidity=60.0,
        door_state=SensorDoorState.CLOSED,
        compressor_status=CompressorStatus.WORKING,
        location=Location(lat=13.0, lon=80.0),
        sequence_number=1,
    )


def test_engine_suggests_reroute_when_critical():
    engine = POLARISIntelligenceEngine()
    assessment = engine.assess(
        shipment=_shipment(),
        reading=_reading(),
        trust_inputs={
            "hmac_valid": True,
            "has_signature": True,
            # Severe physics contradiction → untrusted → critical overall.
            "physics_consistent": False,
            "historical_consistent": True,
            "fresh": True,
            "contradictions": ["measured 4.0°C vs predicted 9.5°C"],
            "severe_physics_contradiction": True,
        },
    )
    assert assessment.overall_risk == "critical"
    # Operator-facing copy: the reroute decision point is named without a
    # raw endpoint URL on the dashboard.
    assert "Reroute decision" in assessment.recommended_action
    assert "/api/" not in assessment.recommended_action
    # Evidence citation is preserved alongside the reroute guidance.
    assert "[evidence:" in assessment.recommended_action


def test_engine_no_reroute_note_when_low_risk():
    engine = POLARISIntelligenceEngine()
    assessment = engine.assess(
        shipment=_shipment(),
        reading=_reading(),
        trust_inputs={
            "hmac_valid": True,
            "has_signature": True,
            "physics_consistent": True,
            "historical_consistent": True,
            "fresh": True,
            "contradictions": [],
            "severe_physics_contradiction": False,
        },
    )
    assert assessment.overall_risk in ("low", "medium")
    assert "Reroute decision" not in assessment.recommended_action
