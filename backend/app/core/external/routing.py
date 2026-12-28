"""OSRM routing client with straight-line fallback.

Uses the public OSRM demo server (no key required) for driving routes and
alternative-path computation. When OSRM is unreachable, falls back to a
great-circle (haversine) estimate with straight-line geometry, clearly
marked ``source="fallback"``.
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

        Returns the primary route plus alternatives. On OSRM failure,
        returns only the straight-line fallback.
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
            return [self._parse_osrm_route(r) for r in routes[: max_alternatives + 1]]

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

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None