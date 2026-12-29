"""Patch #7: Plan B diversion tests.

Covers the depot directory (null-coordinate skipping, built-in corridor
fallback), nearest-depot selection, the ``POST /api/shipments/{id}/reroute``
endpoint (live engine polyline splice, truck-position preservation,
``route_diverted`` audit entry + chain validity, RBAC guard), and
demo-reset cleanliness.
"""

import asyncio
import json
import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.auth.tokens import create_access_token
from app.core.logistics import depots as depots_module
from app.core.logistics.depots import (
    find_depot_by_name,
    find_nearest_depot,
    load_depots,
)
from app.main import app
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment

CHENNAI = Location(lat=13.0827, lon=80.2707, name="Chennai Cold Depot")
BENGALURU = Location(lat=12.9716, lon=77.5946, name="Bengaluru Cold Depot")

SHIPMENT_ID = "DIVERT-001"


def _shipment(shipment_id: str = SHIPMENT_ID) -> Shipment:
    return Shipment(
        shipment_id=shipment_id,
        cargo_type=CargoType.VACCINE,
        origin=CHENNAI,
        destination=BENGALURU,
        route=[CHENNAI, BENGALURU],
        holdover_spec=HoldoverSpec(
            min_temp=2.0, max_temp=8.0, max_excursion_time=3600
        ),
    )


def _auth(role: str) -> dict:
    token, _ = create_access_token(
        subject=role, role=role, secret_key=settings.jwt_secret, ttl_seconds=3600
    )
    return {"Authorization": f"Bearer {token}"}


class FakeRoutingClient:
    """Async stand-in: straight 3-point leg from origin to destination."""

    def __init__(self):
        self.calls = 0

    async def calculate_route(self, origin, destination):
        self.calls += 1
        return {
            "source": "live",
            "fetched_at": "2026-12-28T12:00:00+00:00",
            "is_stale": False,
            "data": {
                "distance_m": 42_000.0,
                "duration_s": 2_520.0,
                "coordinates": [
                    [origin.lon, origin.lat],
                    [
                        (origin.lon + destination.lon) / 2,
                        (origin.lat + destination.lat) / 2,
                    ],
                    [destination.lon, destination.lat],
                ],
                "is_fallback_geometry": False,
            },
        }


def _start(runtime, shipment=None, fake=None):
    """Create + start a simulation with the fake routing client installed."""
    shipment = shipment or _shipment()
    runtime.create_shipment(shipment)
    if fake is not None:
        runtime.engine._routing_client = fake
    runtime.engine.start_simulation(shipment)
    return shipment


# ----------------------------------------------------------------------
# Depot directory
# ----------------------------------------------------------------------
def test_load_depots_falls_back_to_builtin_corridor_set():
    # The shipped dataset has only unverified (null) coordinates, so the
    # built-in corridor fallback must take over — never an empty list.
    depots = load_depots()
    assert depots, "depot directory must never be empty"
    assert len(depots) == 6
    names = {depot["name"] for depot in depots}
    # Dataset facility names are absent (they were skipped)...
    assert "SBP Cold Storage" not in names
    # ...and every built-in is honestly marked approximate + numeric.
    for depot in depots:
        assert depot["coordinate_status"] == "approximate"
        assert isinstance(depot["latitude"], float)
        assert isinstance(depot["longitude"], float)
    # Both demo corridors are covered.
    corridors = {depot["corridor"] for depot in depots}
    assert corridors == {"chennai-bengaluru", "mumbai-delhi"}


def test_load_depots_skips_unverified_facilities(tmp_path, monkeypatch):
    dataset = tmp_path / "cold_depots.json"
    dataset.write_text(
        json.dumps(
            {
                "facilities": [
                    {
                        "name": "Verified Depot",
                        "city": "Chennai",
                        "latitude": 13.08,
                        "longitude": 80.27,
                        "coordinate_status": "verified",
                    },
                    {
                        "name": "No Coords Depot",
                        "city": "Chennai",
                        "latitude": None,
                        "longitude": None,
                        "coordinate_status": "unverified",
                    },
                    {
                        "name": "String Coords Depot",
                        "city": "Chennai",
                        "latitude": "13.0",
                        "longitude": "80.0",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(depots_module, "_dataset_path", lambda: dataset)

    depots = load_depots()
    assert [depot["name"] for depot in depots] == ["Verified Depot"]
    assert depots[0]["coordinate_status"] == "verified"


def test_load_depots_malformed_dataset_falls_back(tmp_path, monkeypatch):
    dataset = tmp_path / "cold_depots.json"
    dataset.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(depots_module, "_dataset_path", lambda: dataset)
    assert len(load_depots()) == 6  # built-in fallback still intact


def test_find_nearest_depot_and_name_lookup():
    depots = load_depots()
    # Near Bengaluru → the Bengaluru-side depot wins.
    nearest = find_nearest_depot(depots, 12.99, 77.58)
    assert nearest["name"] == "Peenya Cold Depot"
    # Near Delhi → Bawana.
    assert find_nearest_depot(depots, 28.65, 77.22)["name"] == "Bawana Cold Depot"
    # Case-insensitive exact-name lookup.
    assert find_depot_by_name(depots, "  peenya cold depot ")["city"] == "Bengaluru"
    assert find_depot_by_name(depots, "Nowhere Depot") is None
    assert find_depot_by_name(depots, "") is None


# ----------------------------------------------------------------------
# Endpoint: contract + engine splice
# ----------------------------------------------------------------------
def test_reroute_nearest_depot_splices_engine_polyline(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'divert.db'}")
    fake = FakeRoutingClient()

    with TestClient(app) as client:
        runtime = app.state.runtime
        shipment = _start(runtime, fake=fake)
        state = runtime.engine.get_simulation(SHIPMENT_ID)
        # Simulate the active engine GPS well ahead of an older persisted
        # reading, which must never rewind the truck at diversion time.
        live_position = runtime.engine._point_along(
            runtime.engine._polylines[SHIPMENT_ID], 0.45
        )
        state.location = Location(lat=live_position[0], lon=live_position[1])
        state.route_progress = 0.45
        reading = runtime.engine.generate_telemetry(state)
        reading.location = CHENNAI
        reading.route_progress = 0.08
        runtime.store.save_reading(reading.model_dump(mode="json"))
        before = (live_position[0], live_position[1])
        old_total = runtime.engine._polylines[SHIPMENT_ID]["total_km"]

        response = client.post(f"/api/shipments/{SHIPMENT_ID}/reroute")
        assert response.status_code == 200
        body = response.json()

        # --- Response contract ------------------------------------------------
        assert body["shipment_id"] == SHIPMENT_ID
        # Nearest built-in depot to the Chennai origin (~39 km great-circle).
        assert body["diverted_to"] == "Sriperumbudur Cold Store"
        assert body["target_type"] == "nearest_depot"
        assert body["distance_km"] == 42.0  # from the fake leg geometry
        assert body["duration_min"] == 42.0
        assert body["provenance"]["source"] == "live"
        assert body["audit_entry_id"].startswith("audit-")
        assert body["coordinate_status"] == "approximate"
        # GeoJSON [lon, lat] polyline terminating at the depot.
        coords = body["coordinates"]
        assert isinstance(coords, list) and len(coords) >= 3
        assert all(
            isinstance(pair, list) and len(pair) == 2 for pair in coords
        )
        assert coords[-1] == [79.9448, 12.9394]
        assert body["target_coords"] == {"lat": 12.9394, "lon": 79.9448}

        # --- Live engine state -------------------------------------------------
        polyline = runtime.engine._polylines[SHIPMENT_ID]
        # The diverted polyline replaces the journey: prefix + leg, ending
        # at the depot (which is far closer than the original destination).
        assert 30.0 < polyline["total_km"] < old_total
        assert polyline["points"][-1] == (12.9394, 79.9448)
        assert state.diversion is not None
        assert state.diversion["target_name"] == "Sriperumbudur Cold Store"
        # The waypoint list now ends at the target too.
        assert runtime.engine.routes[SHIPMENT_ID][-1].name == "Sriperumbudur Cold Store"

        # --- Truck holds its position across the splice -------------------------
        anchored = runtime.engine._point_along(
            polyline, state.diversion["progress"]
        )
        assert abs(anchored[0] - before[0]) < 1e-3
        assert abs(anchored[1] - before[1]) < 1e-3

        # ...and keeps crawling toward the depot on subsequent ticks.
        runtime.engine._update_simulation(state)
        after = state.location
        assert abs(after.lat - before[0]) < 0.02
        assert abs(after.lon - before[1]) < 0.02
        # Progress advanced past the anchor (same wall-clock rate).
        assert state.route_progress >= state.diversion["progress"]

        # Routing was actually consulted for the leg.
        assert fake.calls >= 1


def test_depot_arrival_resumes_original_destination(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-resume.db'}"
    )
    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())
        response = client.post(f"/api/shipments/{SHIPMENT_ID}/reroute")
        assert response.status_code == 200
        state = runtime.engine.get_simulation(SHIPMENT_ID)
        state.route_progress = 1.0
        state.location = Location(lat=12.9394, lon=79.9448)

        event = asyncio.run(runtime.engine.resume_from_diverted_depot(SHIPMENT_ID))

        assert event["event"] == "depot_reached"
        assert event["depot_name"] == "Sriperumbudur Cold Store"
        assert event["destination"] == "Bengaluru Cold Depot"
        assert state.diversion is None
        assert state.route_progress == 0.0
        assert runtime.engine.routes[SHIPMENT_ID][0].lat == pytest.approx(12.9394)
        assert runtime.engine.routes[SHIPMENT_ID][-1].lat == pytest.approx(BENGALURU.lat)


def test_simulation_loop_emits_depot_arrival_and_resumes_route(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-loop.db'}"
    )
    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())
        response = client.post(f"/api/shipments/{SHIPMENT_ID}/reroute")
        assert response.status_code == 200
        state = runtime.engine.get_simulation(SHIPMENT_ID)
        assert state.diversion["original_destination"] is not None

        events = []
        event_seen = threading.Event()

        def capture_event(event):
            events.append(event)
            event_seen.set()

        runtime.engine.add_simulation_event_callback(capture_event)
        state.route_progress = 0.9999
        runtime.engine.speed_multiplier = 36000 / runtime.engine.update_interval

        assert event_seen.wait(timeout=4), "depot arrival event was not emitted"
        assert events[-1]["event"] == "depot_reached"
        assert state.diversion is not None
        assert state.diversion.get("depot_reached") is True
        assert state.route_progress == 1.0
        assert state.diversion["original_destination"]["lat"] == pytest.approx(
            BENGALURU.lat
        )


def test_reroute_ignores_reading_from_previous_simulation_run(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-old-run.db'}"
    )
    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())
        state = runtime.engine.get_simulation(SHIPMENT_ID)
        live_position = runtime.engine._point_along(
            runtime.engine._polylines[SHIPMENT_ID], 0.45
        )
        state.location = Location(lat=live_position[0], lon=live_position[1])
        state.route_progress = 0.45

        stale_reading = runtime.engine.generate_telemetry(state)
        stale_reading.timestamp = state.start_time - timedelta(seconds=1)
        stale_reading.location = CHENNAI
        stale_reading.route_progress = 0.0
        runtime.store.save_reading(stale_reading.model_dump(mode="json"))

        response = client.post(f"/api/shipments/{SHIPMENT_ID}/reroute")
        assert response.status_code == 200
        body = response.json()
        assert body["from_location"]["lat"] == pytest.approx(
            live_position[0], abs=1e-4
        )
        assert body["from_location"]["lon"] == pytest.approx(
            live_position[1], abs=1e-4
        )


def test_reroute_alternative_route_targets_destination(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-alt.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())

        response = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "alternative_route"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["diverted_to"] == "Bengaluru Cold Depot"
        assert body["target_type"] == "alternative_route"
        assert body["target_coords"] == {"lat": 12.9716, "lon": 77.5946}
        assert body["coordinate_status"] == "verified"
        assert body["coordinates"][-1] == [77.5946, 12.9716]


def test_reroute_depot_name_override_is_case_insensitive(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-name.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())

        response = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "nearest_depot", "depot_name": "peenya cold depot"},
        )
        assert response.status_code == 200
        assert response.json()["diverted_to"] == "Peenya Cold Depot"
        assert response.json()["target_coords"] == {"lat": 13.0279, "lon": 77.5197}


# ----------------------------------------------------------------------
# Endpoint: error paths + RBAC
# ----------------------------------------------------------------------
def test_reroute_error_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-err.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())

        # Unknown shipment → 404 (even before the running check).
        assert (
            client.post("/api/shipments/NOPE/reroute").status_code == 404
        )
        # Known shipment, simulation not running → 409.
        runtime.engine.stop_simulation(SHIPMENT_ID)
        assert (
            client.post(f"/api/shipments/{SHIPMENT_ID}/reroute").status_code
            == 409
        )
        # Restart, then: unknown depot name → 404, bad target_type → 422.
        runtime.engine.start_simulation(_shipment())
        assert (
            client.post(
                f"/api/shipments/{SHIPMENT_ID}/reroute",
                json={"depot_name": "Nowhere Depot"},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/shipments/{SHIPMENT_ID}/reroute",
                json={"target_type": "wormhole"},
            ).status_code
            == 422
        )


def test_reroute_rbac_when_auth_enabled(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-auth.db'}"
    )
    monkeypatch.setattr(settings, "auth_enabled", True)

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())

        # No token → 401; viewer → 403; operator/admin → allowed.
        assert client.post(f"/api/shipments/{SHIPMENT_ID}/reroute").status_code == 401
        assert (
            client.post(
                f"/api/shipments/{SHIPMENT_ID}/reroute", headers=_auth("viewer")
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/shipments/{SHIPMENT_ID}/reroute", headers=_auth("operator")
            ).status_code
            == 200
        )


# ----------------------------------------------------------------------
# Audit + reset cleanliness
# ----------------------------------------------------------------------
def test_reroute_audit_entry_keeps_chain_valid(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-audit.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())

        body = client.post(f"/api/shipments/{SHIPMENT_ID}/reroute").json()
        assert body["audit_entry_id"]

        # The route_diverted entry carries the full audit payload.
        entries = client.get("/api/audit/log?limit=50").json()
        diverted = [
            entry
            for entry in entries
            if entry["event_type"] == "route_diverted"
        ]
        assert len(diverted) == 1
        data = diverted[0]["data"]
        assert data["target_name"] == "Sriperumbudur Cold Store"
        assert data["target_coords"] == {"lat": 12.9394, "lon": 79.9448}
        assert data["distance_km"] == 42.0
        assert data["coordinate_status"] == "approximate"
        assert data["reason"].startswith("plan_b_manual_diversion")
        assert data["from_location"]["lat"] == pytest.approx(
            CHENNAI.lat, abs=1e-3
        )

        # Hash chain still verifies end to end.
        verification = client.get("/api/audit/verify").json()
        assert verification["valid"] is True


def test_demo_reset_clears_diversion_state(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'divert-reset.db'}"
    )
    monkeypatch.setattr(settings, "demo_mode", True)

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())
        client.post(f"/api/shipments/{SHIPMENT_ID}/reroute")
        # Persisted diversion block exists before the reset.
        assert "diversion" in runtime.store.get_shipment(SHIPMENT_ID)

        response = client.post("/api/demo/reset")
        assert response.status_code == 200

        # Diverted shipment wiped; reseeded records carry no diversion.
        assert runtime.store.get_shipment(SHIPMENT_ID) is None
        for seeded in runtime.store.list_shipments():
            assert "diversion" not in seeded
        # Engine state is clean: no simulations, no leftover polylines.
        assert runtime.engine.list_simulations() == []
        assert SHIPMENT_ID not in runtime.engine._polylines
        # Fresh audit chain (single demo_reset entry) still verifies.
        verification = client.get("/api/audit/verify").json()
        assert verification["valid"] is True


def test_diverted_leg_matches_main_route_kmh(tmp_path, monkeypatch):
    """Distance-calibrated progress: a diverted leg covers the same real
    distance per tick as the planned corridor, so diverted and non-diverted
    routes travel at the same speed instead of the short leg crawling."""
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'leg-speed.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())
        engine = runtime.engine
        state = engine.get_simulation(SHIPMENT_ID)
        engine.speed_multiplier = 1.0

        # The first tick primes the road geometry; the baseline physical
        # speed must track the geometry the truck actually runs on.
        asyncio.run(engine.prime_route_geometry(SHIPMENT_ID))
        reference_km = state.base_speed_kmh * 10.0
        assert reference_km == pytest.approx(
            engine._polylines[SHIPMENT_ID]["total_km"]
        )
        assert reference_km > 0

        expected_km_per_tick = (
            reference_km * engine.update_interval * engine.speed_multiplier
            / 36000.0
        )

        # Main corridor: km covered per tick.
        before = state.route_progress
        engine._update_simulation(state)
        main_km = (state.route_progress - before) * reference_km
        assert main_km == pytest.approx(expected_km_per_tick)

        # Divert to the nearest depot, then tick on the shorter leg.
        live = engine._point_along(engine._polylines[SHIPMENT_ID], 0.45)
        state.location = Location(lat=live[0], lon=live[1])
        state.route_progress = 0.45
        response = client.post(f"/api/shipments/{SHIPMENT_ID}/reroute")
        assert response.status_code == 200
        new_total = engine._polylines[SHIPMENT_ID]["total_km"]
        assert new_total != pytest.approx(reference_km)

        before = state.route_progress
        engine._update_simulation(state)
        diverted_km = (state.route_progress - before) * new_total
        # Same real-world pace on both legs — that is the whole point.
        assert diverted_km == pytest.approx(expected_km_per_tick, rel=1e-9)
