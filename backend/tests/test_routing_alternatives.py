"""Via-waypoint alternative-route augmentation tests — all HTTP mocked.

Covers the native-alternatives fast path (zero extra calls), the
via-waypoint fallback when OSRM's strict alternatives filter returns
only the primary road (known-corridor highway cities + generic
perpendicular offsets), distance-window and near-duplicate filtering,
distance sorting, capping, caching, and graceful offline degradation.
"""

import math

import httpx

from app.core.external.routing import (
    RoutingClient,
    _CORRIDOR_VIA_CITIES,
    _midpoint_perpendicular_offsets,
    _via_candidates,
    haversine_km,
)
from app.models.shipment import Location

CHENNAI = Location(lat=13.0827, lon=80.2707, name="Chennai")
BENGALURU = Location(lat=12.9716, lon=77.5946, name="Bengaluru")
MUMBAI = Location(lat=19.0760, lon=72.8777, name="Mumbai")
DELHI = Location(lat=28.6139, lon=77.2090, name="Delhi")
# Unknown corridor (no demo-corridor endpoint within ~100 km).
HYDERABAD = Location(lat=17.3850, lon=78.4867, name="Hyderabad")
VIJAYAWADA = Location(lat=16.5062, lon=80.6480, name="Vijayawada")

PRIMARY_ROUTE = {
    "distance": 300_000.0,
    "duration": 19_000.0,
    "geometry": {"coordinates": [[80.27, 13.08], [78.9, 13.0], [77.59, 12.97]]},
}


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _coords_from_request(request: httpx.Request) -> str:
    """Extract the OSRM coordinate string from a mocked request URL."""
    url = str(request.url)
    return url.split("/driving/", 1)[-1].split("?", 1)[0]


def _distinct_via_route(index: int, primary_m: float = 300_000.0) -> dict:
    """A sane via route: 1.1x, 1.15x, 1.2x … of the primary distance.

    All land inside the 0.9x–1.8x window and more than 2% apart, so
    consecutive candidates are genuinely distinct.
    """
    return {
        "distance": round(primary_m * (1.1 + 0.05 * index), 1),
        "duration": 20_000.0 + 500.0 * index,
        "geometry": {"coordinates": [[80.3, 13.1], [78.8, 12.6], [77.6, 12.98]]},
    }


class _ScriptedOSRM:
    """MockTransport handler scripting OSRM by coordinate count.

    Two-point coordinates (the native query) → ``native_routes``.
    Three-point coordinates (a via probe) → ``via_handler(via_coords,
    call_index, request)`` returning a route dict, ``None`` for an
    empty routes list, or raising to simulate a failed probe. Every
    coordinate string is recorded for assertions.
    """

    def __init__(self, native_routes, via_handler=None):
        self.native_routes = native_routes
        self.via_handler = via_handler
        self.calls = []

    @property
    def via_calls(self):
        return [c for c in self.calls if len(c.split(";")) == 3]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        coords = _coords_from_request(request)
        self.calls.append(coords)
        parts = coords.split(";")
        if len(parts) == 2:
            return httpx.Response(200, json={"routes": self.native_routes})
        route = None
        if self.via_handler is not None:
            route = self.via_handler(parts[1], len(self.via_calls) - 1, request)
        if route is None:
            return httpx.Response(200, json={"routes": []})
        return httpx.Response(200, json={"routes": [route]})


def _queried_vias(scripted) -> list:
    """Via points of the recorded via calls as (lon, lat) tuples."""
    return [
        tuple(float(part) for part in call.split(";")[1].split(","))
        for call in scripted.via_calls
    ]


# ----------------------------------------------------------------------
# 1. Native fast path
# ----------------------------------------------------------------------
async def test_native_alternatives_skip_via_queries():
    native = [
        {"distance": 300_000.0, "duration": 19_000.0,
         "geometry": {"coordinates": [[80.27, 13.08], [77.59, 12.97]]}},
        {"distance": 315_000.0, "duration": 20_000.0,
         "geometry": {"coordinates": [[80.3, 13.1], [77.6, 12.98]]}},
        {"distance": 322_000.0, "duration": 21_000.0,
         "geometry": {"coordinates": [[80.25, 13.05], [77.55, 12.95]]}},
    ]
    scripted = _ScriptedOSRM(native)
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    assert result["source"] == "live"
    assert result["data"]["primary"]["distance_m"] == 300_000.0
    assert [a["distance_m"] for a in result["data"]["alternatives"]] == [
        315_000.0,
        322_000.0,
    ]
    # Zero extra calls: the native query already returned ≥ 2 routes.
    assert len(scripted.calls) == 1
    assert scripted.via_calls == []


# ----------------------------------------------------------------------
# 2. Via-waypoint fallback
# ----------------------------------------------------------------------
async def test_single_native_route_triggers_via_augmentation():
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE],
        via_handler=lambda via, i, request: _distinct_via_route(i),
    )
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    assert result["source"] == "live"
    alternatives = result["data"]["alternatives"]
    assert len(alternatives) == 2
    assert [a["distance_m"] for a in alternatives] == [330_000.0, 345_000.0]
    # Every accepted alternative stayed inside the distance window.
    for alt in alternatives:
        assert 0.9 * 300_000.0 <= alt["distance_m"] <= 1.8 * 300_000.0
    # Every candidate is probed (4 corridor vias + 2 perpendicular); the
    # shortest two accepted routes win after sorting.
    assert len(scripted.via_calls) == 6
    # The exact existing Route contract is preserved.
    for route in [result["data"]["primary"], *alternatives]:
        assert route["is_fallback_geometry"] is False
        assert isinstance(route["coordinates"], list)
        assert route["coordinates"]


async def test_known_corridor_vias_are_queried_first():
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE],
        via_handler=lambda via, i, request: _distinct_via_route(i),
    )
    client = RoutingClient(client=_mock_client(scripted))
    await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    # Chennai↔Bengaluru: the corridor's first two highway cities lead.
    chennai_vias = _CORRIDOR_VIA_CITIES[0]["vias"]
    expected = [(lon, lat) for lat, lon in chennai_vias[:2]]
    assert _queried_vias(scripted)[:2] == expected

    # Reverse direction matches the same corridor (generous proximity).
    scripted_rev = _ScriptedOSRM(
        [PRIMARY_ROUTE],
        via_handler=lambda via, i, request: _distinct_via_route(i),
    )
    client_rev = RoutingClient(client=_mock_client(scripted_rev))
    await client_rev.get_alternative_routes(BENGALURU, CHENNAI, max_alternatives=2)
    assert _queried_vias(scripted_rev)[:2] == expected

    # Mumbai↔Delhi: Vadodara (west) and Indore (east) lead.
    scripted_mum = _ScriptedOSRM(
        [PRIMARY_ROUTE],
        via_handler=lambda via, i, request: _distinct_via_route(i),
    )
    client_mum = RoutingClient(client=_mock_client(scripted_mum))
    await client_mum.get_alternative_routes(MUMBAI, DELHI, max_alternatives=2)
    mumbai_vias = _CORRIDOR_VIA_CITIES[1]["vias"]
    expected_mum = [(lon, lat) for lat, lon in mumbai_vias[:2]]
    assert _queried_vias(scripted_mum)[:2] == expected_mum


async def test_unknown_corridor_uses_perpendicular_offsets():
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE],
        via_handler=lambda via, i, request: _distinct_via_route(i),
    )
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(
        HYDERABAD, VIJAYAWADA, max_alternatives=2
    )

    assert len(result["data"]["alternatives"]) == 2
    vias = _queried_vias(scripted)
    assert len(vias) == 2  # perpendicular only — no corridor match
    mid = Location(
        lat=(HYDERABAD.lat + VIJAYAWADA.lat) / 2,
        lon=(HYDERABAD.lon + VIJAYAWADA.lon) / 2,
    )
    gc_km = haversine_km(HYDERABAD, VIJAYAWADA)
    expected_offset = min(max(0.175 * gc_km, 10.0), 90.0)
    for lon, lat in vias:
        point = Location(lat=lat, lon=lon)
        # Sits one clamp-scaled offset away from the midpoint...
        assert abs(haversine_km(point, mid) - expected_offset) < 2.0
        # ...and is nowhere near a known corridor city.
        for corridor in _CORRIDOR_VIA_CITIES:
            for c_lat, c_lon in corridor["vias"]:
                assert haversine_km(point, Location(lat=c_lat, lon=c_lon)) > 15.0
    # The two candidates straddle the midpoint symmetrically.
    avg_lat = sum(lat for _, lat in vias) / 2
    avg_lon = sum(lon for lon, _ in vias) / 2
    assert abs(avg_lat - mid.lat) < 0.05
    assert abs(avg_lon - mid.lon) < 0.05


def test_perpendicular_offsets_unit_geometry():
    offsets = _midpoint_perpendicular_offsets(CHENNAI, BENGALURU, 50.0)
    assert len(offsets) == 2
    mid = Location(
        lat=(CHENNAI.lat + BENGALURU.lat) / 2,
        lon=(CHENNAI.lon + BENGALURU.lon) / 2,
    )
    for lat, lon in offsets:
        assert abs(haversine_km(Location(lat=lat, lon=lon), mid) - 50.0) < 1.0
    avg_lat = (offsets[0][0] + offsets[1][0]) / 2
    avg_lon = (offsets[0][1] + offsets[1][1]) / 2
    assert abs(avg_lat - mid.lat) < 0.01
    assert abs(avg_lon - mid.lon) < 0.01


def test_via_candidates_clamp_short_and_long_trips():
    # Short unknown-corridor trip: offset clamps to the 10 km floor.
    origin = Location(lat=13.0827, lon=80.2707)
    dest = Location(lat=12.98, lon=80.10)  # ~21 km, no corridor match
    candidates = _via_candidates(origin, dest)
    assert len(candidates) == 2
    mid = Location(
        lat=(origin.lat + dest.lat) / 2, lon=(origin.lon + dest.lon) / 2
    )
    for lat, lon in candidates:
        assert abs(haversine_km(Location(lat=lat, lon=lon), mid) - 10.0) < 0.5

    # Long corridor trip: 5 highway vias + 2 perpendicular candidates,
    # the perpendicular ones clamped to the 90 km ceiling.
    corridor = _via_candidates(MUMBAI, DELHI)
    assert len(corridor) == 5 + 2
    mum_mid = Location(
        lat=(MUMBAI.lat + DELHI.lat) / 2, lon=(MUMBAI.lon + DELHI.lon) / 2
    )
    for lat, lon in corridor[5:]:
        assert abs(haversine_km(Location(lat=lat, lon=lon), mum_mid) - 90.0) < 1.0


# ----------------------------------------------------------------------
# 3. Filtering & deduplication
# ----------------------------------------------------------------------
async def test_near_duplicate_via_routes_are_rejected():
    duplicate = {
        "distance": 301_500.0,  # 0.5% off the primary — inside 2% tolerance
        "duration": 19_100.0,
        "geometry": {"coordinates": PRIMARY_ROUTE["geometry"]["coordinates"]},
    }
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE], via_handler=lambda via, i, request: duplicate
    )
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    # Same highway as the primary → nothing accepted.
    assert result["data"]["alternatives"] == []
    # Nothing was ever accepted, so every candidate got probed.
    assert len(scripted.via_calls) == 6  # 4 corridor vias + 2 perpendicular


async def test_duplicate_of_an_accepted_alternative_is_rejected():
    same = _distinct_via_route(0)
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE], via_handler=lambda via, i, request: same
    )
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    # First probe accepted, every later identical probe deduplicated.
    assert len(result["data"]["alternatives"]) == 1
    assert result["data"]["alternatives"][0]["distance_m"] == 330_000.0
    assert len(scripted.via_calls) == 6


def _densify_along(coords, vertices):
    """*vertices* points equally spaced (by chord length) along the
    [lon, lat] polyline *coords* (degree plane — fine for synthetic
    geometry)."""
    pts = [(float(p[0]), float(p[1])) for p in coords if len(p) >= 2]
    seg_lens = [
        math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        for i in range(len(pts) - 1)
    ]
    total = sum(seg_lens)
    step = total / (vertices - 1)
    out = []
    seg_i, consumed = 0, 0.0
    for k in range(vertices):
        target = k * step
        while seg_i < len(seg_lens) - 1 and target > consumed + seg_lens[seg_i]:
            consumed += seg_lens[seg_i]
            seg_i += 1
        t = (target - consumed) / seg_lens[seg_i] if seg_lens[seg_i] else 0.0
        t = max(0.0, min(1.0, t))
        out.append(
            (
                pts[seg_i][0] + (pts[seg_i + 1][0] - pts[seg_i][0]) * t,
                pts[seg_i][1] + (pts[seg_i + 1][1] - pts[seg_i][1]) * t,
            )
        )
    return out


def _dense_parallel_variant(distance_m, lateral_offset_km, vertices=300):
    """A dense 300-vertex route hugging the primary route's polyline but
    shifted laterally (north) by *lateral_offset_km* — parallel twin of
    the same highway corridor."""
    base = PRIMARY_ROUTE["geometry"]["coordinates"]
    dlat = lateral_offset_km / 110.574
    coords = [
        [round(lon, 5), round(lat + dlat, 5)]
        for lon, lat in _densify_along(base, vertices)
    ]
    return {
        "distance": distance_m,
        "duration": 19_500.0,
        "geometry": {"coordinates": coords},
    }


async def test_dense_same_highway_variant_is_rejected():
    """A candidate running parallel within the overlap radius of the
    primary (a service-road variant of the same highway) is rejected even
    though the reference polyline has far fewer vertices than the
    candidate: overlap is point-to-SEGMENT against the FULL reference
    geometry, not point-to-point against sparsely sampled vertices —
    sparse sampling would measure this twin as mostly "distinct"."""
    candidate = _dense_parallel_variant(302_000.0, lateral_offset_km=1.0)
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE], via_handler=lambda via, i, request: candidate
    )
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    # Distance within the 2% tolerance AND full geometric overlap → the
    # highway twin is deduplicated away on every probe.
    assert result["data"]["alternatives"] == []
    assert len(scripted.via_calls) == 6


async def test_dense_route_off_the_highway_is_accepted():
    """Same dense geometry but shifted far enough away that the overlap
    ratio stays below the threshold: near-identical distance alone must
    NOT deduplicate a genuinely different road."""
    candidate = _dense_parallel_variant(301_000.0, lateral_offset_km=10.0)
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE], via_handler=lambda via, i, request: candidate
    )
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    # First probe accepted (overlap ~0 vs the primary); the five
    # identical repeats deduplicate against the accepted route.
    assert len(result["data"]["alternatives"]) == 1
    assert result["data"]["alternatives"][0]["distance_m"] == 301_000.0
    assert len(scripted.via_calls) == 6


async def test_absurd_and_short_detours_are_rejected():
    absurd = {  # 16.7x the primary — cross-country nonsense
        "distance": 5_000_000.0,
        "duration": 300_000.0,
        "geometry": {"coordinates": [[81.0, 14.0], [76.0, 12.0]]},
    }
    short = {  # 0.33x — malformed for a via-constrained route
        "distance": 100_000.0,
        "duration": 6_000.0,
        "geometry": {"coordinates": [[80.3, 13.1], [77.6, 12.98]]},
    }
    good = _distinct_via_route(0)  # 1.1x, distinct geometry

    def handler(via, i, request):
        return {0: absurd, 1: short}.get(i, good)

    scripted = _ScriptedOSRM([PRIMARY_ROUTE], via_handler=handler)
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    alternatives = result["data"]["alternatives"]
    assert len(alternatives) == 1
    assert alternatives[0]["distance_m"] == 330_000.0
    # The window never reached need=2, so all candidates were probed.
    assert len(scripted.via_calls) == 6


# ----------------------------------------------------------------------
# 4. Sorting, capping, caching
# ----------------------------------------------------------------------
async def test_alternatives_sorted_by_distance_and_capped():
    far = {"distance": 350_000.0, "duration": 22_000.0,
           "geometry": {"coordinates": [[80.3, 13.1], [78.8, 12.6], [77.6, 12.98]]}}
    near = {"distance": 320_000.0, "duration": 21_000.0,
            "geometry": {"coordinates": [[80.28, 13.06], [78.7, 12.7], [77.58, 12.96]]}}

    # Query order deliberately far-then-near; the result must sort up.
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE], via_handler=lambda via, i, request: far if i == 0 else near
    )
    client = RoutingClient(client=_mock_client(scripted))
    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)
    assert [a["distance_m"] for a in result["data"]["alternatives"]] == [
        320_000.0,
        350_000.0,
    ]


async def test_max_alternatives_caps_results_and_probe_count():
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE],
        via_handler=lambda via, i, request: _distinct_via_route(i),
    )
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=1)

    assert len(result["data"]["alternatives"]) == 1
    # All candidates are probed even though the cap is already met.
    assert len(scripted.via_calls) == 6


async def test_augmented_result_is_cached():
    scripted = _ScriptedOSRM(
        [PRIMARY_ROUTE],
        via_handler=lambda via, i, request: _distinct_via_route(i),
    )
    client = RoutingClient(client=_mock_client(scripted))

    first = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)
    calls_after_first = len(scripted.calls)
    second = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    assert first["source"] == "live"
    assert second["source"] == "cached"
    # No refetch: the augmented list (primary + vias) is cached as one.
    assert len(scripted.calls) == calls_after_first
    assert second["data"]["alternatives"] == first["data"]["alternatives"]


# ----------------------------------------------------------------------
# 5. Graceful degradation
# ----------------------------------------------------------------------
async def test_via_query_failures_never_crash():
    def failing_via(via, i, request):
        raise httpx.ConnectError("via probe failed", request=request)

    scripted = _ScriptedOSRM([PRIMARY_ROUTE], via_handler=failing_via)
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    # The native primary survived; the failed probes were skipped.
    assert result["source"] == "live"
    assert result["data"]["primary"]["distance_m"] == 300_000.0
    assert result["data"]["alternatives"] == []
    assert len(scripted.via_calls) == 6


async def test_offline_returns_straight_line_fallback():
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("OSRM unreachable", request=request)

    client = RoutingClient(client=_mock_client(fail))
    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    assert result["source"] == "fallback"
    assert result["data"]["alternatives"] == []
    assert result["data"]["primary"]["is_fallback_geometry"] is True


async def test_empty_native_routes_fall_back():
    scripted = _ScriptedOSRM([])  # {"routes": []} → ValueError inside fetch
    client = RoutingClient(client=_mock_client(scripted))

    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)

    assert result["source"] == "fallback"
    assert result["data"]["alternatives"] == []
    assert result["data"]["primary"]["is_fallback_geometry"] is True