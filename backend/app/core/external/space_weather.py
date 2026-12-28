"""NOAA Space Weather Prediction Center (SWPC) client.

Surfaces active space-weather alerts (geomagnetic storms, radio blackouts,
solar radiation storms, particle flux events) and derives a GPS-disruption
risk level. Space weather can degrade GNSS accuracy and HF/satellite
communication links, which matters for telemetry continuity and
navigation resilience — it is a resilience input, not a critical
dependency: every method degrades gracefully when SWPC is unreachable.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings
from app.core.external.cache import ExternalAPICache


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


def _classify_alert(alert: Dict[str, Any]) -> Dict[str, Any]:
    """Classify a raw SWPC alert into category and severity hints."""
    product_id = str(alert.get("product_id", "")).upper()
    message = str(alert.get("message", "")).lower()

    category = "other"
    if product_id.startswith("R") or "radio blackout" in message:
        category = "radio_blackout"
    elif product_id.startswith("G") or "geomagnetic" in message:
        category = "geomagnetic"
    elif product_id.startswith("S") or "solar radiation" in message or "radiation storm" in message:
        category = "solar_radiation"
    elif "proton" in message or "electron" in message or product_id.startswith(("E", "P")):
        category = "particle_flux"

    severity = "warning"
    if "warning" in message:
        severity = "warning"
    elif "watch" in message:
        severity = "watch"
    elif "alert" in message:
        severity = "alert"

    return {
        "product_id": product_id,
        "category": category,
        "severity": severity,
        "issue_datetime": alert.get("issue_datetime"),
        "message": str(alert.get("message", ""))[:500],
    }


class SpaceWeatherClient:
    """Client for NOAA SWPC alerts with TTL caching."""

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
        self._base_url = base_url or settings.noaa_swpc_base_url
        self._timeout = timeout if timeout is not None else settings.external_api_timeout
        self._cache_ttl = cache_ttl if cache_ttl is not None else settings.space_weather_cache_ttl

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout)
        return self._client

    async def _fetch_json(self, url: str) -> Any:
        client = await self._get_client()
        response = await client.get(url)
        response.raise_for_status()
        return response.json()

    async def get_active_alerts(self) -> Dict[str, Any]:
        """Active space-weather alerts, classified by category."""
        key = "swpc:alerts"

        async def fetch() -> Optional[List[Dict[str, Any]]]:
            payload = await self._fetch_json(f"{self._base_url}/alerts.json")
            if not isinstance(payload, list):
                raise ValueError("unexpected SWPC alerts payload")
            return [_classify_alert(a) for a in payload if isinstance(a, dict)]

        value, source, fetched_at, is_stale = await self.cache.get_or_fetch(
            key, fetch, self._cache_ttl
        )
        if value is None:
            response = _fallback_response("space weather data unavailable")
            response["fetched_at"] = (fetched_at or datetime.now(timezone.utc)).isoformat()
            if source != "fallback":
                response["source"] = source
            return response

        return {
            "source": source,
            "fetched_at": fetched_at.isoformat() if fetched_at else _now_iso(),
            "is_stale": is_stale,
            "data": {"alerts": value, "count": len(value)},
        }

    async def check_gps_disruption_risk(self) -> Dict[str, Any]:
        """Derive GNSS/GPS disruption risk from active alerts.

        Heuristic (documented, not an official SWPC product):
        - radio blackout or geomagnetic warning  -> high
        - geomagnetic watch/alert or solar radiation storm -> medium
        - other active alerts                    -> low
        - no alerts                              -> minimal
        """
        alerts_response = await self.get_active_alerts()
        alerts = (alerts_response.get("data") or {}).get("alerts") or []

        if alerts_response.get("source") in ("fallback",):
            return {
                "source": "fallback",
                "fetched_at": _now_iso(),
                "is_stale": True,
                "data": {
                    "risk_level": "unknown",
                    "reason": "space weather feed unavailable",
                    "contributing_alerts": [],
                },
            }

        contributing: List[Dict[str, Any]] = []
        risk_level = "minimal"
        rank = {"minimal": 0, "low": 1, "medium": 2, "high": 3}

        for alert in alerts:
            category = alert.get("category")
            severity = alert.get("severity")
            if category in ("radio_blackout",) or (category == "geomagnetic" and severity == "warning"):
                level = "high"
            elif category in ("geomagnetic", "solar_radiation"):
                level = "medium"
            else:
                level = "low"
            if rank[level] > rank[risk_level]:
                risk_level = level
            contributing.append(
                {
                    "product_id": alert.get("product_id"),
                    "category": category,
                    "severity": severity,
                    "mapped_risk": level,
                }
            )

        reason = (
            "no active space-weather alerts"
            if not alerts
            else f"{len(alerts)} active alert(s); highest mapped risk: {risk_level}"
        )
        return {
            "source": alerts_response.get("source", "live"),
            "fetched_at": alerts_response.get("fetched_at", _now_iso()),
            "is_stale": bool(alerts_response.get("is_stale")),
            "data": {
                "risk_level": risk_level,
                "reason": reason,
                "contributing_alerts": contributing,
            },
        }

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None