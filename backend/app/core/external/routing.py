"""OSRM routing client with straight-line fallback.

Uses the public OSRM demo server (no key required) for driving routes and
alternative-path computation. When OSRM is unreachable, falls back to a
great-circle (haversine) estimate with straight-line geometry, clearly
marked ``source="fallback"``.

Alternative-route strategy (Re-route stepper):

1. **Native fast path** — one OSRM call with ``alternatives=<n>``; when
   the server returns ≥ 2 routes the result is used as-is (zero extra
   calls).
2. **Via-waypoint augmentation** — the demo server's strict alternatives
   filter frequently returns only the primary road for long highway
   corridors. In that case candidate detour via-points are probed:
   known-corridor highway cities first (Chennai↔Bengaluru, Mumbai↔Delhi,
   matched generously within ~100 km of the endpoints), then generic
   perpendicular offsets from the origin→destination midpoint so the
   trick works on any corridor. Candidates are filtered (distance window
   vs the primary route) and deduplicated (near-identical distance +
   geometry), sorted by distance/duration, and capped at
   ``max_alternatives``. Every via query reuses the cached httpx client
   and timeout; a single failing candidate never sinks the fetch.
"""

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import settings
from app.core.external.cache import ExternalAPICache
from app.models.shipment import Location

# Rough average speed for fallback duration estimates (km/h).
_FALLBACK_SPEED_KMH = 60.0

# --- Via-waypoint augmentation tuning -------------------------------------
# Lateral offset of the generic midpoint candidates, as a fraction of the
# great-circle distance, clamped so short trips still detour visibly and
# long trips stay on sane highways.
_VIA_OFFSET_FRACTION = 0.175
_VIA_OFFSET_MIN_KM = 10.0
_VIA_OFFSET_MAX_KM = 90.0

# Generous endpoint proximity for matching a known demo corridor.
_CORRIDOR_MATCH_RADIUS_KM = 100.0

# Known demo corridors and the real highway cities that make judges
# recognisable alternatives (west/east variants interleaved so the first
# two accepted alternatives are geographically distinct).
_CORRIDOR_VIA_CITIES: Tuple[Dict[str, Any], ...] = (
    {
        "name": "chennai-bengaluru",
        "endpoints": ((13.0827, 80.2707), (12.9716, 77.5946)),  # Chennai, Bengaluru
        "vias": (
            (13.2178, 79.1003),  # Chittoor
            (12.2253, 79.0747),  # Tiruvannamalai
            (13.1367, 78.1292),  # Kolar
            (12.5236, 78.2160),  # Krishnagiri
        ),
    },
    {
        "name": "mumbai-delhi",
        "endpoints": ((19.0760, 72.8777), (28.6139, 77.2090)),  # Mumbai, Delhi
        "vias": (
            (22.3072, 73.1812),  # Vadodara  (western NH48 family)
            (22.7196, 75.8577),  # Indore    (eastern family)
            (26.9124, 75.7873),  # Jaipur    (western NH48 family)
            (26.2183, 78.1731),  # Gwalior   (eastern family)
            (27.1767, 78.0081),  # Agra      (eastern family)
        ),
    },
)

# A via candidate must stay within this distance window around the primary
# route: > 1.8x is an absurd cross-country detour, < 0.9x is malformed (a
# via-constrained route cannot legitimately beat the fastest unconstrained
# route by that much).
_VIA_ROUTE_MIN_RATIO = 0.9
_VIA_ROUTE_MAX_RATIO = 1.8

# Near-duplicate rejection: distances within 2% AND ≥ 80% of the
# candidate's sampled vertices lying within 1.5 km of the reference
# polyline. Overlap is measured as point-to-SEGMENT distance against the
# reference's FULL geometry via a uniform grid index — sparse
# point-to-point sampling underestimates overlap on long routes (60
# samples on a 1300 km corridor sit ~22 km apart, so even the exact same
# highway can measure as "distinct").
_DUPLICATE_DISTANCE_TOLERANCE = 0.02
_DUPLICATE_OVERLAP_RATIO = 0.8
_DUPLICATE_POINT_RADIUS_KM = 1.5
_OVERLAP_SAMPLE_LIMIT = 150
_OVERLAP_GRID_CELL_KM = 2.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def haversine_km(a: Location, b: Location) -> float:
    """Great-circle distance between two locations in kilometres."""
    radius_km = 6371.0
    lat1, lon1 = math.radians(a.lat), math.radians(a.lon)
    lat2, lon2 = math.radians(b.lat), math.radians(b.lon)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius_km * math.asin(math.sqrt(h))


def _straight_line_route(origin: Location, destination: Location) -> Dict[str, Any]:
    distance_km = haversine_km(origin, destination)
    distance_m = distance_km * 1000.0
    duration_s = (distance_km / _FALLBACK_SPEED_KMH) * 3600.0
    return {
        "distance_m": round(distance_m, 1),
        "duration_s": round(duration_s, 1),
        "coordinates": [
            [origin.lon, origin.lat],
            [destination.lon, destination.lat],
        ],
        "is_fallback_geometry": True,
    }


def _route_distance_m(route: Dict[str, Any]) -> Optional[float]:
    """Finite, positive ``distance_m`` of a parsed route, else ``None``."""
    value = route.get("distance_m")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and number > 0 else None


def _midpoint_perpendicular_offsets(
    origin: Location, destination: Location, offset_km: float
) -> List[Tuple[float, float]]:
    """Two via candidates offset perpendicularly left/right of the line.

    Computed in a local equirectangular kilometre frame anchored at the
    origin→destination midpoint (x = east, y = north), so the lateral
    offset is the same in kilometres at any latitude. Returns a list of
    ``(lat, lon)`` tuples — left side first.
    """
    mid_lat = (origin.lat + destination.lat) / 2.0
    mid_lon = (origin.lon + destination.lon) / 2.0
    km_per_deg_lat = 110.574
    km_per_deg_lon = 111.320 * math.cos(math.radians(mid_lat))
    if abs(km_per_deg_lon) < 1e-6:  # polar degenerate: keep the frame sane
        km_per_deg_lon = 1e-6
    # Direction vector of the line in the local km frame.
    dx = (destination.lon - origin.lon) * km_per_deg_lon
    dy = (destination.lat - origin.lat) * km_per_deg_lat
    length = math.hypot(dx, dy)
    if length < 1e-9:  # identical points: fall back to due-east offsets
        dx, dy, length = 1.0, 0.0, 1.0
    # Unit perpendicular (left of travel direction), then ± offset_km.
    px, py = -dy / length, dx / length
    offsets: List[Tuple[float, float]] = []
    for side in (1.0, -1.0):
        x = px * offset_km * side
        y = py * offset_km * side
        offsets.append(
            (
                round(mid_lat + y / km_per_deg_lat, 4),
                round(mid_lon + x / km_per_deg_lon, 4),
            )
        )
    return offsets


def _corridor_vias(origin: Location, destination: Location) -> Tuple:
    """Highway vias of a known demo corridor, else an empty tuple.

    Generous ~100 km endpoint proximity match in either direction, so a
    truck that has moved slightly off the seeded origin still gets the
    corridor's real-world highway cities.
    """
    for corridor in _CORRIDOR_VIA_CITIES:
        (a_lat, a_lon), (b_lat, b_lon) = corridor["endpoints"]
        endpoint_a = Location(lat=a_lat, lon=a_lon)
        endpoint_b = Location(lat=b_lat, lon=b_lon)
        forward = (
            haversine_km(origin, endpoint_a) <= _CORRIDOR_MATCH_RADIUS_KM
            and haversine_km(destination, endpoint_b) <= _CORRIDOR_MATCH_RADIUS_KM
        )
        backward = (
            haversine_km(origin, endpoint_b) <= _CORRIDOR_MATCH_RADIUS_KM
            and haversine_km(destination, endpoint_a) <= _CORRIDOR_MATCH_RADIUS_KM
        )
        if forward or backward:
            return corridor["vias"]
    return ()


def _via_candidates(
    origin: Location, destination: Location
) -> List[Tuple[float, float]]:
    """Ordered via candidates: known-corridor highway cities first, then
    generic perpendicular midpoint offsets (~17.5% of the great-circle
    distance, clamped to [10, 90] km so short and long trips both detour
    sensibly)."""
    candidates: List[Tuple[float, float]] = list(
        _corridor_vias(origin, destination)
    )
    gc_km = haversine_km(origin, destination)
    offset_km = min(
        max(_VIA_OFFSET_FRACTION * gc_km, _VIA_OFFSET_MIN_KM),
        _VIA_OFFSET_MAX_KM,
    )
    candidates.extend(
        _midpoint_perpendicular_offsets(origin, destination, offset_km)
    )
    return candidates


def _latlon_points(route: Dict[str, Any]) -> List[Tuple[float, float]]:
    """All valid (lat, lon) pairs from a parsed route's GeoJSON
    ``[lon, lat]`` geometry, in order."""
    coords = route.get("coordinates") or []
    points: List[Tuple[float, float]] = []
    for pair in coords:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            continue
        try:
            lon, lat = float(pair[0]), float(pair[1])
        except (TypeError, ValueError):
            continue
        points.append((lat, lon))
    return points


def _stride_sample(
    points: List[Tuple[float, float]], limit: int
) -> List[Tuple[float, float]]:
    """Stride-sampled view of *points* with at most *limit* entries."""
    if not points:
        return []
    stride = max(1, math.ceil(len(points) / limit))
    return points[::stride]


def _to_km_frame(
    points: List[Tuple[float, float]], anchor_lat: float, anchor_lon: float
) -> List[Tuple[float, float]]:
    """Project (lat, lon) pairs into a local equirectangular kilometre
    frame anchored at (anchor_lat, anchor_lon) — x = east, y = north."""
    km_per_deg_lat = 110.574
    km_per_deg_lon = 111.320 * math.cos(math.radians(anchor_lat))
    if abs(km_per_deg_lon) < 1e-6:  # polar degenerate: keep the frame sane
        km_per_deg_lon = 1e-6
    return [
        ((lon - anchor_lon) * km_per_deg_lon, (lat - anchor_lat) * km_per_deg_lat)
        for lat, lon in points
    ]


def _point_segment_distance_km(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    """Distance from point (px, py) to the segment a→b, in the km frame."""
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / length_sq
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


class _PolylineGridIndex:
    """Uniform-grid index for nearest-segment distance queries against a
    polyline in a local kilometre frame.

    Every segment is bucketed into each cell its bounding box touches
    after expansion by *radius_km*. A query point within *radius_km* of
    the polyline then finds that segment in its own cell (the point lies
    inside the expanded box), so a single-cell lookup suffices — no
    O(points × segments) scan.
    """

    __slots__ = ("_cell_km", "_grid")

    def __init__(
        self, points_km: List[Tuple[float, float]], radius_km: float, cell_km: float
    ) -> None:
        self._cell_km = cell_km
        grid: Dict[Tuple[int, int], List[Tuple[float, float, float, float]]] = {}
        for (ax, ay), (bx, by) in zip(points_km, points_km[1:]):
            segment = (ax, ay, bx, by)
            cx_range = range(
                math.floor((min(ax, bx) - radius_km) / cell_km),
                math.floor((max(ax, bx) + radius_km) / cell_km) + 1,
            )
            cy_range = range(
                math.floor((min(ay, by) - radius_km) / cell_km),
                math.floor((max(ay, by) + radius_km) / cell_km) + 1,
            )
            for cx in cx_range:
                for cy in cy_range:
                    grid.setdefault((cx, cy), []).append(segment)
        self._grid = grid

    def min_distance_km(self, x: float, y: float) -> float:
        """Minimum distance from (x, y) to any indexed segment (km)."""
        cell = (math.floor(x / self._cell_km), math.floor(y / self._cell_km))
        best = float("inf")
        for ax, ay, bx, by in self._grid.get(cell, ()):
            distance = _point_segment_distance_km(x, y, ax, ay, bx, by)
            if distance < best:
                best = distance
        return best


class RoutingClient:
    """Client for OSRM driving routes with TTL caching and fallback."""

    def __init__(
        self,
        cache: Optional[ExternalAPICache] = None,
        client: Optional[httpx.AsyncClient] = None,
        base_url: Optional[str] = None,
        timeout: Optional[float] = None,
        cache_ttl: Optional[float] = None,
    ) -> None:
        self.cache = cache or ExternalAPICache()
        self._client = client
        self._base_url = base_url or settings.osrm_base_url
        self._timeout = timeout if timeout is not None else settings.external_api_timeout
        self._cache_ttl = cache_ttl if cache_ttl is not None else settings.routing_cache_ttl

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout)
        return self._client

    async def _fetch_json(self, url: str, params: Dict[str, Any]) -> Dict[str, Any]:
        client = await self._get_client()
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()

    @staticmethod
    def cache_key(origin: Location, destination: Location, alternatives: int) -> str:
        return (
            f"route:{round(origin.lat, 4)},{round(origin.lon, 4)}"
            f";{round(destination.lat, 4)},{round(destination.lon, 4)}:{alternatives}"
        )

    @staticmethod
    def _parse_osrm_route(route: Dict[str, Any]) -> Dict[str, Any]:
        geometry = (route.get("geometry") or {}).get("coordinates") or []
        return {
            "distance_m": route.get("distance"),
            "duration_s": route.get("duration"),
            "coordinates": geometry,
            "is_fallback_geometry": False,
        }

    async def calculate_route(self, origin: Location, destination: Location) -> Dict[str, Any]:
        """Primary driving route between two locations."""
        key = self.cache_key(origin, destination, alternatives=0)

        async def fetch() -> Optional[Dict[str, Any]]:
            coords = f"{origin.lon},{origin.lat};{destination.lon},{destination.lat}"
            payload = await self._fetch_json(
                f"{self._base_url}/route/v1/driving/{coords}",
                {"overview": "full", "geometries": "geojson"},
            )
            routes = payload.get("routes") or []
            if not routes:
                raise ValueError("OSRM returned no routes")
            return self._parse_osrm_route(routes[0])

        value, source, fetched_at, is_stale = await self.cache.get_or_fetch(
            key, fetch, self._cache_ttl
        )
        if value is None:
            # Graceful fallback: great-circle estimate, straight-line geometry.
            fallback = _straight_line_route(origin, destination)
            return {
                "source": "fallback",
                "fetched_at": (fetched_at or datetime.now(timezone.utc)).isoformat(),
                "is_stale": True,
                "data": fallback,
                "error": "OSRM unavailable; great-circle estimate used",
            }

        return {
            "source": source,
            "fetched_at": fetched_at.isoformat() if fetched_at else _now_iso(),
            "is_stale": is_stale,
            "data": value,
        }

    async def get_alternative_routes(
        self,
        origin: Location,
        destination: Location,
        max_alternatives: int = 3,
    ) -> Dict[str, Any]:
        """Alternative routes (for rerouting recommendations).

        Returns the primary route plus alternatives. Native OSRM
        ``alternatives`` results are preferred (fast path, zero extra
        calls); when the server returns fewer than 2 routes the primary
        road is augmented with via-waypoint detours (known-corridor
        highway cities first, then generic perpendicular midpoint
        offsets). On OSRM failure, returns only the straight-line
        fallback.
        """
        key = self.cache_key(origin, destination, alternatives=max_alternatives)

        async def fetch() -> Optional[List[Dict[str, Any]]]:
            coords = f"{origin.lon},{origin.lat};{destination.lon},{destination.lat}"
            payload = await self._fetch_json(
                f"{self._base_url}/route/v1/driving/{coords}",
                {
                    "overview": "full",
                    "geometries": "geojson",
                    "alternatives": max_alternatives,
                },
            )
            routes = payload.get("routes") or []
            if not routes:
                raise ValueError("OSRM returned no routes")
            parsed = [self._parse_osrm_route(r) for r in routes[: max_alternatives + 1]]
            if len(parsed) >= 2:
                # Fast path: the native alternatives are already distinct
                # enough — no extra via queries.
                return parsed
            # The strict alternatives filter returned only the primary
            # road: probe via-waypoints for genuinely distinct detours.
            primary = parsed[0]
            vias = await self._augment_with_vias(
                origin, destination, primary, max_alternatives
            )
            return [primary, *vias]

        value, source, fetched_at, is_stale = await self.cache.get_or_fetch(
            key, fetch, self._cache_ttl
        )
        if value is None:
            fallback = _straight_line_route(origin, destination)
            return {
                "source": "fallback",
                "fetched_at": (fetched_at or datetime.now(timezone.utc)).isoformat(),
                "is_stale": True,
                "data": {"primary": fallback, "alternatives": []},
                "error": "OSRM unavailable; great-circle estimate used",
            }

        return {
            "source": source,
            "fetched_at": fetched_at.isoformat() if fetched_at else _now_iso(),
            "is_stale": is_stale,
            "data": {
                "primary": value[0],
                "alternatives": value[1:],
            },
        }

    async def _augment_with_vias(
        self,
        origin: Location,
        destination: Location,
        primary: Dict[str, Any],
        need: int,
    ) -> List[Dict[str, Any]]:
        """Collect up to *need* genuinely distinct alternatives by probing
        candidate via-points (``{origin};{via};{destination}``).

        Never raises: a candidate whose OSRM call fails, falls outside
        the distance window around the primary route, or near-duplicates
        the primary / an already-accepted route is simply skipped.
        Every candidate is probed, so the *shortest* accepted detours
        win regardless of candidate order: the accepted set is sorted
        by distance (tie-break duration) and capped at *need*.
        """
        accepted: List[Dict[str, Any]] = []
        if need <= 0:
            return accepted
        references: List[Dict[str, Any]] = [primary]
        for via_lat, via_lon in _via_candidates(origin, destination):
            coords = (
                f"{origin.lon},{origin.lat};"
                f"{via_lon},{via_lat};"
                f"{destination.lon},{destination.lat}"
            )
            try:
                payload = await self._fetch_json(
                    f"{self._base_url}/route/v1/driving/{coords}",
                    {"overview": "full", "geometries": "geojson"},
                )
            except Exception:
                # One bad candidate never sinks the whole fetch.
                continue
            routes = payload.get("routes") or []
            if not routes:
                continue
            candidate = self._parse_osrm_route(routes[0])
            if not self._passes_distance_window(candidate, primary):
                continue
            if any(
                self._is_near_duplicate(candidate, reference)
                for reference in references
            ):
                continue
            accepted.append(candidate)
            references.append(candidate)
        accepted.sort(key=lambda route: (route["distance_m"], route.get("duration_s") or 0.0))
        return accepted[:need]

    @staticmethod
    def _passes_distance_window(
        candidate: Dict[str, Any], primary: Dict[str, Any]
    ) -> bool:
        """True when the candidate stays within [_VIA_ROUTE_MIN_RATIO,
        _VIA_ROUTE_MAX_RATIO] of the primary route's distance."""
        candidate_km = _route_distance_m(candidate)
        primary_km = _route_distance_m(primary)
        if candidate_km is None or primary_km is None:
            return False
        return (
            _VIA_ROUTE_MIN_RATIO * primary_km
            <= candidate_km
            <= _VIA_ROUTE_MAX_RATIO * primary_km
        )

    @classmethod
    def _is_near_duplicate(
        cls, candidate: Dict[str, Any], reference: Dict[str, Any]
    ) -> bool:
        """True when two routes are effectively the same road: distance
        within 2% AND ≥ 80% of the candidate's sampled points lying
        within 1.5 km of the reference polyline."""
        candidate_km = _route_distance_m(candidate)
        reference_km = _route_distance_m(reference)
        if candidate_km is None or reference_km is None:
            return False
        if (
            abs(candidate_km - reference_km) / reference_km
            > _DUPLICATE_DISTANCE_TOLERANCE
        ):
            return False
        return (
            cls._geometry_overlap_ratio(candidate, reference)
            >= _DUPLICATE_OVERLAP_RATIO
        )

    @staticmethod
    def _geometry_overlap_ratio(
        route_a: Dict[str, Any], route_b: Dict[str, Any]
    ) -> float:
        """Fraction of route_a's sampled vertices within
        _DUPLICATE_POINT_RADIUS_KM of route_b's FULL polyline.

        Distances are point-to-segment (via a uniform grid index), not
        point-to-point: sparse vertex sampling on long highways would
        otherwise measure even an identical road as mostly "distinct".
        """
        a_points = _stride_sample(_latlon_points(route_a), _OVERLAP_SAMPLE_LIMIT)
        b_points = _latlon_points(route_b)
        if not a_points or len(b_points) < 2:
            return 0.0
        anchor_lat, anchor_lon = b_points[0]
        a_frame = _to_km_frame(a_points, anchor_lat, anchor_lon)
        b_frame = _to_km_frame(b_points, anchor_lat, anchor_lon)
        index = _PolylineGridIndex(
            b_frame, _DUPLICATE_POINT_RADIUS_KM, _OVERLAP_GRID_CELL_KM
        )
        hits = sum(
            1
            for x, y in a_frame
            if index.min_distance_km(x, y) <= _DUPLICATE_POINT_RADIUS_KM
        )
        return hits / len(a_frame)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None