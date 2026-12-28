"""NASA POWER satellite-derived environmental data client.

Provides solar radiation and near-surface meteorology from satellite
observations. Note: POWER data describes the environment *around* the
shipment (solar heat load, ambient conditions); it does not measure the
interior of a refrigerated container.

All failures degrade gracefully with source/fetched_at/is_stale metadata.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings
from app.core.external.cache import ExternalAPICache
from app.models.shipment import Location

# NASA POWER parameter short names.
POWER_PARAMETERS = ["ALLSKY_SFC_SW_DWN", "T2M", "RH", "WS"]
POWER_COMMUNITY = "RE"  # Renewable energy community


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fallback_response(reason: str) -> Dict[str, Any]:
    return {
        "source": "fallback",
        "fetched_at": _now_iso(),
        "is_stale": True,
        "data": None,
        "error": reason,
    }


class SatelliteClient:
    """Client for the NASA POWER daily API with TTL caching."""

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
        self._base_url = base_url or settings.nasa_power_base_url
        self._timeout = timeout if timeout is not None else settings.external_api_timeout
        self._cache_ttl = cache_ttl if cache_ttl is not None else settings.satellite_cache_ttl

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
    def cache_key(lat: float, lon: float, date_str: str) -> str:
        return f"power:{round(lat, 3)}:{round(lon, 3)}:{date_str}"

    @staticmethod
    def _parse_power(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Extract parameter values from a POWER JSON response."""
        properties = payload.get("properties") or {}
        parameter = properties.get("parameter") or {}
        if not parameter:
            return None

        def _clean(values: Dict[str, Any]) -> List[float]:
            # POWER encodes missing data as -999 (or -999.0).
            return [
                v for v in values.values()
                if isinstance(v, (int, float)) and v != -999
            ]

        result: Dict[str, Any] = {}
        mapping = {
            "solar_radiation": "ALLSKY_SFC_SW_DWN",
            "temperature": "T2M",
            "humidity": "RH",
            "wind_speed": "WS",
        }
        for key, param_name in mapping.items():
            values = parameter.get(param_name)
            if isinstance(values, dict):
                cleaned = _clean(values)
                result[key] = round(sum(cleaned) / len(cleaned), 2) if cleaned else None
        return result or None

    async def get_solar_radiation(
        self,
        lat: float,
        lon: float,
        date: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Solar radiation and related near-surface data for a point/day."""
        date = date or datetime.now(timezone.utc)
        date_str = date.strftime("%Y%m%d")
        key = self.cache_key(lat, lon, date_str)

        async def fetch() -> Optional[Dict[str, Any]]:
            payload = await self._fetch_json(
                f"{self._base_url}/daily/point",
                {
                    "parameters": ",".join(POWER_PARAMETERS),
                    "community": POWER_COMMUNITY,
                    "longitude": lon,
                    "latitude": lat,
                    "start": date_str,
                    "end": date_str,
                    "format": "JSON",
                },
            )
            return self._parse_power(payload)

        value, source, fetched_at, is_stale = await self.cache.get_or_fetch(
            key, fetch, self._cache_ttl
        )
        if value is None:
            response = _fallback_response("satellite data unavailable")
            response["fetched_at"] = (fetched_at or datetime.now(timezone.utc)).isoformat()
            if source != "fallback":
                response["source"] = source
            return response

        return {
            "source": source,
            "fetched_at": fetched_at.isoformat() if fetched_at else _now_iso(),
            "is_stale": is_stale,
            "data": value,
        }

    async def get_route_environmental_data(self, route: List[Location]) -> Dict[str, Any]:
        """Environmental context along a route (first/mid/last waypoints)."""
        if not route:
            return _fallback_response("empty route")

        sampled = route if len(route) <= 3 else [route[0], route[len(route) // 2], route[-1]]
        points: List[Dict[str, Any]] = []
        severity = {"live": 0, "cached": 1, "stale": 2, "fallback": 3}
        worst = "live"
        for point in sampled:
            result = await self.get_solar_radiation(point.lat, point.lon)
            points.append({"lat": point.lat, "lon": point.lon, **result})
            if severity.get(result.get("source"), 3) > severity.get(worst, 0):
                worst = result.get("source", "fallback")

        return {
            "source": worst,
            "fetched_at": _now_iso(),
            "is_stale": worst in ("stale", "fallback"),
            "points": points,
        }

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None