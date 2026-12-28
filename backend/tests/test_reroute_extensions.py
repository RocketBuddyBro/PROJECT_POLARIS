"""Patch #7 extension: Emergency Divert / Re-route endpoint tests.

Covers ``GET /api/shipments/{id}/nearby-depots`` (dynamic haversine
sorting from the live GPS anchor, origin fallback), the
``restore_original`` reroute (polyline back to the original destination
+ ``route_restored`` audit entry + cleared diversion record), and
``alternative_route`` with ``route_index`` (exact OSRM alternative
splice + ``route_changed`` audit + 422 on out-of-range indices).
"""

from fastapi.testclient import TestClient

from app.config import settings
from app.core.external.routing import haversine_km
from app.main import app
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment

CHENNAI = Location(lat=13.0827, lon=80.2707, name="Chennai Cold Depot")
BENGALURU = Location(lat=12.9716, lon=77.5946, name="Bengaluru Cold Depot")

SHIPMENT_ID = "EXT-001"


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


class FakeRoutingClient:
    """Straight primary leg + two clearly distinguishable OSRM alternatives.

    Alternative *k* bows its midpoint by ``k * (0.01, 0.05)`` degrees so
    tests can assert which exact road the engine spliced.
    """

    def __init__(self):
        self.calls = 0
        self.alt_calls = 0

    def _leg(self, origin, destination, offset):
        return {
            "distance_m": 42_000.0 + offset * 5_000.0,
            "duration_s": 2_520.0,
            "coordinates": [
                [origin.lon, origin.lat],
                [
                    (origin.lon + destination.lon) / 2 + offset * 0.01,
                    (origin.lat + destination.lat) / 2 + offset * 0.05,
                ],
                [destination.lon, destination.lat],
            ],
            "is_fallback_geometry": False,
        }

    async def calculate_route(self, origin, destination):
        self.calls += 1
        return {
            "source": "live",
            "fetched_at": "2026-12-28T12:00:00+00:00",
            "is_stale": False,
            "data": self._leg(origin, destination, 0.0),
        }

    async def get_alternative_routes(self, origin, destination, max_alternatives=3):
        self.alt_calls += 1
        return {
            "source": "live",
            "fetched_at": "2026-12-28T12:00:00+00:00",
            "is_stale": False,
            "data": {
                "primary": self._leg(origin, destination, 0.0),
                "alternatives": [
                    self._leg(origin, destination, 1.0),
                    self._leg(origin, destination, 2.0),
                ][:max_alternatives],
            },
        }


def _start(runtime, shipment=None, fake=None):
    """Create + start a simulation with the fake routing client installed."""
    shipment = shipment or _shipment()
    runtime.create_shipment(shipment)
    if fake is not None:
        runtime.engine._routing_client = fake
        # The reroute endpoint resolves road alternatives through the
        # app-level routing client; keep both ends pointed at the fake.
        app.state.routing_client = fake
    runtime.engine.start_simulation(shipment)
    return shipment


def _audit_entries(client):
    return client.get("/api/audit/log?limit=50").json()


# ----------------------------------------------------------------------
# GET /api/shipments/{id}/nearby-depots
# ----------------------------------------------------------------------
def test_nearby_depots_sort_dynamically_from_live_gps(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'nearby.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())
        state = runtime.engine.get_simulation(SHIPMENT_ID)
        # Teleport the truck next to Bengaluru.
        state.location = Location(lat=12.99, lon=77.58)

        response = client.get(f"/api/shipments/{SHIPMENT_ID}/nearby-depots")
        assert response.status_code == 200
        body = response.json()
        assert body["shipment_id"] == SHIPMENT_ID
        assert body["anchor"] == {"lat": 12.99, "lon": 77.58, "source": "live_gps"}

        depots = body["depots"]
        assert len(depots) == 6
        for depot in depots:
            assert {
                "name",
                "city",
                "lat",
                "lon",
                "distance_km",
                "coordinate_status",
            } <= set(depot)
        # Nearest → farthest ordering.
        distances = [depot["distance_km"] for depot in depots]
        assert distances == sorted(distances)
        # From Bengaluru the Peenya depot wins.
        assert depots[0]["name"] == "Peenya Cold Depot"
        # The reported distance matches an independent haversine compute.
        first = depots[0]
        expected = haversine_km(
            Location(lat=12.99, lon=77.58),
            Location(lat=first["lat"], lon=first["lon"]),
        )
        assert abs(first["distance_km"] - expected) < 0.05


def test_nearby_depots_resort_when_the_truck_moves(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'nearby-move.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())
        state = runtime.engine.get_simulation(SHIPMENT_ID)

        # Near Chennai → Sriperumbudur leads.
        state.location = Location(lat=13.05, lon=80.05)
        first = client.get(
            f"/api/shipments/{SHIPMENT_ID}/nearby-depots"
        ).json()["depots"][0]
        assert first["name"] == "Sriperumbudur Cold Store"

        # Same truck, Delhi side → the ordering completely changes.
        state.location = Location(lat=28.65, lon=77.22)
        second = client.get(
            f"/api/shipments/{SHIPMENT_ID}/nearby-depots"
        ).json()["depots"]
        assert second[0]["name"] == "Bawana Cold Depot"
        assert [d["name"] for d in second][:2] == [
            "Bawana Cold Depot",
            "Indore Cold Depot",
        ]


def test_nearby_depots_falls_back_to_origin_without_simulation(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'nearby-origin.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment())  # created, never started

        response = client.get(f"/api/shipments/{SHIPMENT_ID}/nearby-depots")
        assert response.status_code == 200
        body = response.json()
        assert body["anchor"]["source"] == "origin"
        assert body["anchor"]["lat"] == CHENNAI.lat
        assert body["anchor"]["lon"] == CHENNAI.lon
        # From the Chennai origin, Sriperumbudur is the closest (~39 km).
        assert body["depots"][0]["name"] == "Sriperumbudur Cold Store"
        assert body["depots"][0]["distance_km"] < 45.0


def test_nearby_depots_unknown_shipment_is_404(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'nearby-404.db'}"
    )

    with TestClient(app) as client:
        response = client.get("/api/shipments/NOPE/nearby-depots")
        assert response.status_code == 404


# ----------------------------------------------------------------------
# POST reroute — restore_original
# ----------------------------------------------------------------------
def test_restore_original_returns_to_destination_and_logs_audit(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'restore.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=FakeRoutingClient())

        # Emergency Divert first: nearest depot from Chennai.
        diverted = client.post(f"/api/shipments/{SHIPMENT_ID}/reroute")
        assert diverted.status_code == 200
        assert diverted.json()["diverted_to"] == "Sriperumbudur Cold Store"

        # ...then Restore.
        response = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "restore_original"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["target_type"] == "restore_original"
        assert body["route_index"] is None
        assert body["diverted_to"] == "Bengaluru Cold Depot"
        assert body["target_coords"] == {"lat": BENGALURU.lat, "lon": BENGALURU.lon}

        # The live polyline now terminates at the original destination.
        polyline = runtime.engine._polylines[SHIPMENT_ID]
        assert polyline["points"][-1] == (BENGALURU.lat, BENGALURU.lon)

        # The persisted diversion record is cleared.
        record = runtime.store.get_shipment(SHIPMENT_ID)
        assert record["diversion"] is None

        # Audit: exactly one route_restored entry; the chain stays valid.
        entries = _audit_entries(client)
        restored = [
            entry for entry in entries if entry["event_type"] == "route_restored"
        ]
        assert len(restored) == 1
        assert restored[0]["data"]["target_name"] == "Bengaluru Cold Depot"
        assert client.get("/api/audit/verify").json()["valid"] is True


def test_restore_original_requires_running_simulation(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'restore-409.db'}"
    )

    with TestClient(app) as client:
        runtime = app.state.runtime
        runtime.create_shipment(_shipment())  # created, never started

        response = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "restore_original"},
        )
        assert response.status_code == 409


# ----------------------------------------------------------------------
# POST reroute — alternative_route with route_index
# ----------------------------------------------------------------------
def test_alternative_route_index_splices_selected_alternative(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'alt-index.db'}"
    )
    fake = FakeRoutingClient()

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=fake)

        response = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "alternative_route", "route_index": 1},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["target_type"] == "alternative_route"
        assert body["route_index"] == 1
        assert body["diverted_to"] == "Bengaluru Cold Depot"
        assert body["provenance"]["source"] == "live"
        # The alternatives endpoint was consulted (not the primary road).
        assert fake.alt_calls == 1

        # The polyline terminates at the original destination and passes
        # through alternative 1's distinctive midpoint.
        polyline = runtime.engine._polylines[SHIPMENT_ID]
        assert polyline["points"][-1] == (BENGALURU.lat, BENGALURU.lon)
        from_loc = body["from_location"]
        mid_lat = (from_loc["lat"] + BENGALURU.lat) / 2 + 0.05
        mid_lon = (from_loc["lon"] + BENGALURU.lon) / 2 + 0.01
        assert any(
            abs(lat - mid_lat) < 1e-3 and abs(lon - mid_lon) < 1e-3
            for lat, lon in polyline["points"]
        )

        # Audit: route_changed carrying the selected index.
        entries = _audit_entries(client)
        changed = [
            entry for entry in entries if entry["event_type"] == "route_changed"
        ]
        assert len(changed) == 1
        assert changed[0]["data"]["route_index"] == 1

        # The truck keeps crawling along the new polyline.
        state = runtime.engine.get_simulation(SHIPMENT_ID)
        runtime.engine._update_simulation(state)
        assert state.diversion is not None


def test_alternative_route_index_zero_uses_primary_road(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'alt-zero.db'}"
    )
    fake = FakeRoutingClient()

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=fake)

        response = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "alternative_route", "route_index": 0},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["route_index"] == 0
        # Primary road: the engine fetched it itself, alternatives unused.
        assert fake.alt_calls == 0
        assert fake.calls >= 1

        # Geometry is the un-bowed primary leg (midpoint without offsets).
        polyline = runtime.engine._polylines[SHIPMENT_ID]
        from_loc = body["from_location"]
        mid_lat = (from_loc["lat"] + BENGALURU.lat) / 2
        mid_lon = (from_loc["lon"] + BENGALURU.lon) / 2
        assert any(
            abs(lat - mid_lat) < 1e-3 and abs(lon - mid_lon) < 1e-3
            for lat, lon in polyline["points"]
        )

        entries = _audit_entries(client)
        changed = [
            entry for entry in entries if entry["event_type"] == "route_changed"
        ]
        assert len(changed) == 1
        assert changed[0]["data"]["route_index"] == 0


def test_alternative_route_index_out_of_range_is_422(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'alt-422.db'}"
    )
    fake = FakeRoutingClient()  # only 2 alternatives available

    with TestClient(app) as client:
        runtime = app.state.runtime
        _start(runtime, fake=fake)

        response = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "alternative_route", "route_index": 3},
        )
        assert response.status_code == 422
        assert "2 alternative" in response.json()["detail"]

        # Negative indices are rejected by the request model.
        negative = client.post(
            f"/api/shipments/{SHIPMENT_ID}/reroute",
            json={"target_type": "alternative_route", "route_index": -1},
        )
        assert negative.status_code == 422

        # Nothing was spliced: the route still ends at the destination
        # from the original start (no route_changed audit entry either).
        entries = _audit_entries(client)
        assert not [
            entry for entry in entries if entry["event_type"] == "route_changed"
        ]