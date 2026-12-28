"""Open-Meteo weather client for route-level environmental intelligence.

Free API, no key required. All failures degrade gracefully: responses
always carry ``source`` / ``fetched_at`` / ``is_stale`` metadata and a
``data`` payload (``None`` when no data could be obtained at all).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings
from app.core.external.cache import ExternalAPICache
from app.models.shipment import Location

# Variables requested from Open-Meteo (hourly block).
HOURLY_VARIABLES = [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "wind_speed_10m",
    "weather_code",
    "shortwave_radiation",
]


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


class WeatherClient:
    """Client for the Open-Meteo forecast API with TTL caching."""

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
        self._base_url = base_url or settings.open_meteo_base_url
        self._timeout = timeout if timeout is not None else settings.external_api_timeout
        self._cache_ttl = cache_ttl if cache_ttl is not None else settings.weather_cache_ttl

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
    def cache_key(lat: float, lon: float) -> str:
        return f"weather:{round(lat, 3)}:{round(lon, 3)}"

    def _extract_point(self, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Pick the hourly record closest to the current time."""
        hourly = payload.get("hourly") or {}
        times = hourly.get("time") or []
        if not times:
            return None

        now = datetime.now(timezone.utc)
        best_index = 0
        best_delta = None
        for index, raw_time in enumerate(times):
            try:
                point_time = datetime.fromisoformat(str(raw_time)).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            delta = abs((point_time - now).total_seconds())
            if best_delta is None or delta < best_delta:
                best_delta = delta
                best_index = index

        point = {
            "time": times[best_index],
            "temperature": (hourly.get("temperature_2m") or [None] * len(times))[best_index],
            "humidity": (hourly.get("relative_humidity_2m") or [None] * len(times))[best_index],
            "precipitation": (hourly.get("precipitation") or [None] * len(times))[best_index],
            "wind_speed": (hourly.get("wind_speed_10m") or [None] * len(times))[best_index],
            "weather_code": (hourly.get("weather_code") or [None] * len(times))[best_index],
            "shortwave_radiation": (hourly.get("shortwave_radiation") or [None] * len(times))[best_index],
        }
        return point

    async def get_current_weather(self, lat: float, lon: float) -> Dict[str, Any]:
        """Current conditions at a point (nearest hourly record)."""
        key = self.cache_key(lat, lon)

        async def fetch() -> Optional[Dict[str, Any]]:
            payload = await self._fetch_json(
                f"{self._base_url}/forecast",
                {
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": ",".join(HOURLY_VARIABLES),
                    "forecast_days": 1,
                    "past_days": 1,
                    "timezone": "UTC",
                },
            )
            return self._extract_point(payload)

        value, source, fetched_at, is_stale = await self.cache.get_or_fetch(
            key, fetch, self._cache_ttl
        )
        if value is None:
            response = _fallback_response("weather data unavailable")
            response["fetched_at"] = (fetched_at or datetime.now(timezone.utc)).isoformat()
            response["source"] = source if source != "fallback" else "fallback"
            return response

        return {
            "source": source,
            "fetched_at": fetched_at.isoformat() if fetched_at else _now_iso(),
            "is_stale": is_stale,
            "data": value,
        }

    async def get_route_weather(self, route: List[Location], max_points: int = 5) -> Dict[str, Any]:
        """Weather along a route (sampled waypoints), plus an aggregate.

        ``source`` reflects the worst underlying status: fallback > stale >
        cached > live.
        """
        if not route:
            return _fallback_response("empty route")

        sampled = route if len(route) <= max_points else [
            route[0],
            route[len(route) // 2],
            route[-1],
        ]

        points: List[Dict[str, Any]] = []
        severity = {"live": 0, "cached": 1, "stale": 2, "fallback": 3}
        worst = "live"
        for point in sampled:
            result = await self.get_current_weather(point.lat, point.lon)
            points.append({"lat": point.lat, "lon": point.lon, **result})
            if severity.get(result.get("source"), 3) > severity.get(worst, 0):
                worst = result.get("source", "fallback")

        fetched_times = [p.get("fetched_at") for p in points if p.get("fetched_at")]
        aggregate_values = [p.get("data") for p in points if p.get("data")]
        aggregate = None
        if aggregate_values:
            def _avg(key: str) -> Optional[float]:
                values = [v[key] for v in aggregate_values if isinstance(v.get(key), (int, float))]
                return round(sum(values) / len(values), 2) if values else None

            aggregate = {
                "temperature": _avg("temperature"),
                "humidity": _avg("humidity"),
                "precipitation": _avg("precipitation"),
                "wind_speed": _avg("wind_speed"),
                "shortwave_radiation": _avg("shortwave_radiation"),
            }

        return {
            "source": worst,
            "fetched_at": max(fetched_times) if fetched_times else _now_iso(),
            "is_stale": worst in ("stale", "fallback"),
            "points": points,
            "aggregate": aggregate,
        }

    async def get_forecast(self, lat: float, lon: float, days: int = 7) -> Dict[str, Any]:
        """Daily-ish forecast summary for a point."""
        key = f"forecast:{round(lat, 3)}:{round(lon, 3)}:{days}"

        async def fetch() -> Optional[Dict[str, Any]]:
            payload = await self._fetch_json(
                f"{self._base_url}/forecast",
                {
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": ",".join(HOURLY_VARIABLES),
                    "forecast_days": max(1, min(days, 16)),
                    "timezone": "UTC",
                },
            )
            hourly = payload.get("hourly") or {}
            times = hourly.get("time") or []
            if not times:
                return None
            return {
                "time": times,
                "temperature": hourly.get("temperature_2m") or [],
                "humidity": hourly.get("relative_humidity_2m") or [],
                "precipitation": hourly.get("precipitation") or [],
                "wind_speed": hourly.get("wind_speed_10m") or [],
                "weather_code": hourly.get("weather_code") or [],
                "shortwave_radiation": hourly.get("shortwave_radiation") or [],
            }

        value, source, fetched_at, is_stale = await self.cache.get_or_fetch(
            key, fetch, self._cache_ttl
        )
        if value is None:
            response = _fallback_response("forecast data unavailable")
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

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None