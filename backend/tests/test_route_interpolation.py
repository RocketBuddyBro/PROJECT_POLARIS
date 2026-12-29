"""Route-polyline interpolation tests.

Covers the simulation-loop route fix:
- piecewise-linear fallback through every waypoint (including the Indore
  checkpoint) when OSRM is unavailable,
- cumulative-distance interpolation along OSRM road geometry when available
  (starts at origin, ends at destination, stays on the polyline),
- geometry resolved exactly once per simulation start (no per-tick calls).
"""

import asyncio

import pytest

from app.core.external.routing import haversine_km
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import ThermalModel
from app.models.shipment import CargoType, HoldoverSpec, Location, Shipment

MUMBAI = Location(lat=19.076, lon=72.8777, name="Mumbai Fresh Hub")
INDORE = Location(lat=22.7196, lon=75.8577, name="Indore Checkpoint")
DELHI = Location(lat=28.6139, lon=77.209, name="Delhi North Cold Store")

# GeoJSON [lon, lat] polyline standing in for an OSRM response.
OSRM_COORDS = [
    [72.8777, 19.076],
    [73.5, 20.2],
    [74.6, 21.4],
    [75.8577, 22.7196],
    [76.4, 25.0],
    [77.209, 28.6139],
]


def make_shipment() -> Shipment:
    return Shipment(
        shipment_id="TST-ROUTE-001",
        cargo_type=CargoType.PRODUCE,
        origin=MUMBAI,
        destination=DELHI,
        route=[MUMBAI, INDORE, DELHI],
        holdover_spec=HoldoverSpec(min_temp=4.0, max_temp=12.0, max_excursion_time=7200),
    )


class FakeRoutingClient:
    """Async stand-in for RoutingClient.calculate_route."""

    def __init__(self, result=None, error=None):
        self.calls = 0
        self._result = result
        self._error = error

    async def calculate_route(self, origin, destination):
        self.calls += 1
        if self._error is not None:
            raise self._error
        return self._result


class BlockingRoutingClient:
    """Routing client whose response can be released after a route change."""

    def __init__(self, result):
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self._result = result

    async def calculate_route(self, origin, destination):
        self.started.set()
        await self.release.wait()
        return self._result


def live_result(coords=OSRM_COORDS):
    return {
        "source": "live",
        "fetched_at": "2026-12-28T12:00:00+00:00",
        "is_stale": False,
        "data": {
            "distance_m": 1323440.0,
            "duration_s": 66172.0,
            "coordinates": coords,
            "is_fallback_geometry": False,
        },
    }


def distance_to_polyline_km(lat: float, lon: float, points) -> float:
    """Minimum planar-approx distance (degrees) from a point to the polyline."""
    best = float("inf")
    for (lat1, lon1), (lat2, lon2) in zip(points, points[1:]):
        dx, dy = lon2 - lon1, lat2 - lat1
        span = dx * dx + dy * dy
        if span == 0:
            distance = ((lon - lon1) ** 2 + (lat - lat1) ** 2) ** 0.5
        else:
            t = max(0.0, min(1.0, ((lon - lon1) * dx + (lat - lat1) * dy) / span))
            distance = ((lon - (lon1 + t * dx)) ** 2 + (lat - (lat1 + t * dy)) ** 2) ** 0.5
        best = min(best, distance)
    return best


# --------------------------------------------------------------------------
# Piecewise fallback (no OSRM)
# --------------------------------------------------------------------------

def test_piecewise_fallback_hits_indore_checkpoint():
    engine = SimulationEngine(ThermalModel(), update_interval=0.05)
    shipment = make_shipment()
    engine.start_simulation(shipment)
    sid = shipment.shipment_id

    first_leg = haversine_km(MUMBAI, INDORE)
    second_leg = haversine_km(INDORE, DELHI)
    progress_at_indore = first_leg / (first_leg + second_leg)

    at_indore = engine._interpolate_location(sid, progress_at_indore)
    assert at_indore.lat == pytest_approx(INDORE.lat)
    assert at_indore.lon == pytest_approx(INDORE.lon)

    # Endpoints still exact.
    assert engine._interpolate_location(sid, 0.0).lat == pytest_approx(MUMBAI.lat)
    assert engine._interpolate_location(sid, 1.0).lat == pytest_approx(DELHI.lat)

    # The old origin->destination shortcut must be gone: a quarter of the
    # way along the journey sits on the Mumbai->Indore leg, not on the
    # direct Mumbai->Delhi line.
    quarter = engine._interpolate_location(sid, progress_at_indore / 2)
    direct = distance_to_polyline_km(
        quarter.lat, quarter.lon,
        [(MUMBAI.lat, MUMBAI.lon), (DELHI.lat, DELHI.lon)],
    )
    assert distance_to_polyline_km(
        quarter.lat, quarter.lon,
        [(MUMBAI.lat, MUMBAI.lon), (INDORE.lat, INDORE.lon)],
    ) < 1e-6
    assert direct > 0.01


def pytest_approx(value):
    """Coordinate tolerance: the engine rounds positions to 4 decimals."""
    return pytest.approx(value, abs=1e-3)


# --------------------------------------------------------------------------
# OSRM road geometry
# --------------------------------------------------------------------------

def test_osrm_polyline_starts_at_origin_and_ends_at_destination():
    client = FakeRoutingClient(result=live_result())
    engine = SimulationEngine(ThermalModel(), update_interval=0.05, routing_client=client)
    shipment = make_shipment()
    engine.start_simulation(shipment)
    sid = shipment.shipment_id

    asyncio.run(engine.prime_route_geometry(sid))

    start = engine._interpolate_location(sid, 0.0)
    end = engine._interpolate_location(sid, 1.0)
    assert (start.lat, start.lon) == (19.076, 72.8777)
    assert (end.lat, end.lon) == (28.6139, 77.209)


def test_osrm_interpolation_stays_on_polyline():
    client = FakeRoutingClient(result=live_result())
    engine = SimulationEngine(ThermalModel(), update_interval=0.05, routing_client=client)
    shipment = make_shipment()
    engine.start_simulation(shipment)
    sid = shipment.shipment_id
    asyncio.run(engine.prime_route_geometry(sid))

    road_points = [(lat, lon) for lon, lat in OSRM_COORDS]
    for step in range(1, 10):
        location = engine._interpolate_location(sid, step / 10)
        assert distance_to_polyline_km(location.lat, location.lon, road_points) < 1e-3

    # Exact segment hit: halfway along segment 4 (index 3 -> 4).
    cumulative = [0.0]
    for (lat1, lon1), (lat2, lon2) in zip(road_points, road_points[1:]):
        cumulative.append(
            cumulative[-1] + haversine_km(
                Location(lat=lat1, lon=lon1), Location(lat=lat2, lon=lon2)
            )
        )
    total = cumulative[-1]
    target = cumulative[3] + (cumulative[4] - cumulative[3]) * 0.5
    location = engine._interpolate_location(sid, target / total)
    mid_lat = (road_points[3][0] + road_points[4][0]) / 2
    mid_lon = (road_points[3][1] + road_points[4][1]) / 2
    assert location.lat == pytest_approx(mid_lat)
    assert location.lon == pytest_approx(mid_lon)


# --------------------------------------------------------------------------
# Graceful offline fallback
# --------------------------------------------------------------------------

def test_offline_or_fallback_source_keeps_waypoint_polyline():
    for client in (
        FakeRoutingClient(error=RuntimeError("OSRM unreachable")),
        FakeRoutingClient(result={
            "source": "fallback",
            "fetched_at": None,
            "is_stale": True,
            "data": {"coordinates": [[72.8777, 19.076], [77.209, 28.6139]],
                     "is_fallback_geometry": True},
        }),
        None,
    ):
        engine = SimulationEngine(ThermalModel(), update_interval=0.05, routing_client=client)
        shipment = make_shipment()
        engine.start_simulation(shipment)
        sid = shipment.shipment_id
        asyncio.run(engine.prime_route_geometry(sid))

        first_leg = haversine_km(MUMBAI, INDORE)
        second_leg = haversine_km(INDORE, DELHI)
        location = engine._interpolate_location(sid, first_leg / (first_leg + second_leg))
        assert location.lat == pytest_approx(INDORE.lat)
        assert location.lon == pytest_approx(INDORE.lon)


# --------------------------------------------------------------------------
# Resolution cost: once per start, never per tick
# --------------------------------------------------------------------------

def test_geometry_resolved_once_per_start_not_per_tick():
    client = FakeRoutingClient(result=live_result())
    engine = SimulationEngine(ThermalModel(), update_interval=0.05, routing_client=client)
    shipment = make_shipment()
    engine.start_simulation(shipment)
    sid = shipment.shipment_id

    assert client.calls == 0  # start is synchronous; no fetch yet

    async def prime_and_tick():
        await engine.prime_route_geometry(sid)
        await engine.prime_route_geometry(sid)  # idempotent
        state = engine.get_simulation(sid)
        for _ in range(5):
            engine._update_simulation(state)
            engine.generate_telemetry(state)

    asyncio.run(prime_and_tick())
    assert client.calls == 1


def test_run_loop_primes_geometry_exactly_once():
    client = FakeRoutingClient(result=live_result())
    engine = SimulationEngine(ThermalModel(), update_interval=0.02, routing_client=client)
    shipment = make_shipment()
    engine.start_simulation(shipment)

    async def drive():
        task = asyncio.create_task(engine.run())
        await asyncio.sleep(0.1)  # several ticks at 20 ms
        engine.stop()
        try:
            await asyncio.wait_for(task, timeout=2)
        except asyncio.TimeoutError:
            task.cancel()

    asyncio.run(drive())
    assert client.calls == 1


def test_stale_initial_geometry_does_not_replace_a_diversion():
    async def drive():
        client = BlockingRoutingClient(live_result())
        engine = SimulationEngine(
            ThermalModel(), update_interval=0.05, routing_client=client
        )
        shipment = make_shipment()
        engine.start_simulation(shipment)
        sid = shipment.shipment_id
        pending_prime = asyncio.create_task(engine.prime_route_geometry(sid))
        try:
            await asyncio.wait_for(client.started.wait(), timeout=2.0)

            state = engine.get_simulation(sid)
            target = Location(lat=20.0, lon=74.0)
            await engine.divert_to(
                sid,
                target.lat,
                target.lon,
                route_override={
                    "source": "live",
                    "data": {
                        "coordinates": [
                            [state.location.lon, state.location.lat],
                            [target.lon, target.lat],
                        ]
                    },
                },
            )
            diverted_polyline = engine._polylines[sid]
            diverted_progress = state.route_progress
            diverted_location = state.location
        finally:
            client.release.set()
            await pending_prime

        assert engine._polylines[sid] is diverted_polyline
        assert diverted_polyline["points"][-1] == (target.lat, target.lon)
        assert engine.get_simulation(sid) is state
        assert state.diversion is not None
        assert state.diversion["target_coords"] == {
            "lat": target.lat,
            "lon": target.lon,
        }
        assert state.route_progress == diverted_progress
        assert state.location == diverted_location

    asyncio.run(drive())


def test_stale_initial_geometry_does_not_replace_a_restarted_run():
    async def drive():
        client = BlockingRoutingClient(live_result())
        engine = SimulationEngine(
            ThermalModel(), update_interval=0.05, routing_client=client
        )
        shipment = make_shipment()
        engine.start_simulation(shipment)
        sid = shipment.shipment_id
        pending_prime = asyncio.create_task(engine.prime_route_geometry(sid))
        try:
            await asyncio.wait_for(client.started.wait(), timeout=2.0)

            engine.stop_simulation(sid)
            restarted_shipment = make_shipment()
            restarted_state = engine.start_simulation(restarted_shipment)
            restarted_polyline = engine._polylines[sid]
            restarted_progress = restarted_state.route_progress
            restarted_location = restarted_state.location
        finally:
            client.release.set()
            await pending_prime

        assert engine._polylines[sid] is restarted_polyline
        assert restarted_polyline["points"] == [
            (MUMBAI.lat, MUMBAI.lon),
            (INDORE.lat, INDORE.lon),
            (DELHI.lat, DELHI.lon),
        ]
        assert engine.get_simulation(sid) is restarted_state
        assert restarted_state.route_progress == restarted_progress == 0.0
        assert restarted_state.location == restarted_location == restarted_shipment.origin

    asyncio.run(drive())


@pytest.mark.parametrize(
    ("target_lat", "target_lon", "expect_longer"),
    [
        (21.0, 74.0, False),
        (35.0, 90.0, True),
    ],
    ids=["shorter-diversion", "longer-diversion"],
)
def test_physical_distance_per_tick_stays_constant_after_diversion(
    target_lat, target_lon, expect_longer
):
    engine = SimulationEngine(ThermalModel(), update_interval=60.0)
    shipment = make_shipment()
    state = engine.start_simulation(shipment)
    sid = shipment.shipment_id
    initial_polyline = engine._polylines[sid]
    engine.speed_multiplier = 3.0
    expected_distance_km = (
        state.base_speed_kmh * engine.speed_multiplier
        * engine.update_interval / 3600.0
    )

    state.route_progress = 0.25
    state.location = engine._interpolate_location(sid, state.route_progress)
    progress_before = state.route_progress
    engine._update_simulation(state)
    distance_before_diversion = (
        state.route_progress - progress_before
    ) * initial_polyline["total_km"]
    assert distance_before_diversion == pytest.approx(expected_distance_km)

    target = Location(lat=target_lat, lon=target_lon)
    asyncio.run(
        engine.divert_to(
            sid,
            target.lat,
            target.lon,
            route_override={
                "source": "live",
                "data": {
                    "coordinates": [
                        [state.location.lon, state.location.lat],
                        [target.lon, target.lat],
                    ]
                },
            },
        )
    )
    diverted_polyline = engine._polylines[sid]
    if expect_longer:
        assert diverted_polyline["total_km"] > initial_polyline["total_km"]
    else:
        assert diverted_polyline["total_km"] < initial_polyline["total_km"]

    progress_before = state.route_progress
    engine._update_simulation(state)
    distance_after_diversion = (
        state.route_progress - progress_before
    ) * diverted_polyline["total_km"]
    assert distance_after_diversion == pytest.approx(expected_distance_km)


def test_stale_initial_geometry_does_not_replace_route_after_progress_advances():
    async def drive():
        client = BlockingRoutingClient(live_result())
        engine = SimulationEngine(
            ThermalModel(), update_interval=0.05, routing_client=client
        )
        shipment = make_shipment()
        engine.start_simulation(shipment)
        sid = shipment.shipment_id
        pending_prime = asyncio.create_task(engine.prime_route_geometry(sid))
        try:
            await asyncio.wait_for(client.started.wait(), timeout=2.0)

            state = engine.get_simulation(sid)
            original_polyline = engine._polylines[sid]
            engine._update_simulation(state)
            advanced_progress = state.route_progress
            advanced_location = state.location
        finally:
            client.release.set()
            await asyncio.wait_for(pending_prime, timeout=2.0)

        assert engine.get_simulation(sid) is state
        assert advanced_progress > 0.0
        assert state.route_progress == advanced_progress
        assert state.location == advanced_location
        assert engine._polylines[sid] is original_polyline

    asyncio.run(drive())


def test_stale_initial_geometry_does_not_replace_in_place_changed_route_points():
    async def drive():
        client = BlockingRoutingClient(live_result())
        engine = SimulationEngine(
            ThermalModel(), update_interval=0.05, routing_client=client
        )
        shipment = make_shipment()
        engine.start_simulation(shipment)
        sid = shipment.shipment_id
        pending_prime = asyncio.create_task(engine.prime_route_geometry(sid))
        try:
            await asyncio.wait_for(client.started.wait(), timeout=2.0)

            state = engine.get_simulation(sid)
            original_route = engine.routes[sid]
            original_origin = original_route[0]
            original_polyline = engine._polylines[sid]
            original_points = tuple(original_polyline["points"])
            original_origin.lat += 0.1
            changed_latitude = original_origin.lat
        finally:
            client.release.set()
            await asyncio.wait_for(pending_prime, timeout=2.0)

        assert engine.get_simulation(sid) is state
        assert engine.routes[sid] is original_route
        assert original_route[0] is original_origin
        assert original_origin.lat == changed_latitude
        assert engine._polylines[sid] is original_polyline
        assert tuple(original_polyline["points"]) == original_points

    asyncio.run(drive())
