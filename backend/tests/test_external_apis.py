"""Tests for external API adapters — all HTTP mocked, no live internet.

Covers provenance metadata (source/fetched_at/is_stale), TTL caching,
stale-on-error fallback, and payload parsing for every adapter.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.core.external.cache import ExternalAPICache
from app.core.external.weather import WeatherClient
from app.core.external.satellite import SatelliteClient
from app.core.external.space_weather import SpaceWeatherClient
from app.core.external.routing import RoutingClient, haversine_km
from app.models.shipment import Location

CHENNAI = Location(lat=13.0827, lon=80.2707, name="Chennai")
BENGALURU = Location(lat=12.9716, lon=77.5946, name="Bengaluru")


def _ok_handler(payload):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    return handler


def _failing_handler(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("simulated network failure", request=request)


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# ----------------------------------------------------------------------
# Cache
# ----------------------------------------------------------------------
async def test_cache_live_then_cached():
    cache = ExternalAPICache()
    calls = {"n": 0}

    async def fetch():
        calls["n"] += 1
        return {"v": calls["n"]}

    value, source, fetched_at, is_stale = await cache.get_or_fetch("k", fetch, ttl=60)
    assert value == {"v": 1}
    assert source == "live"
    assert not is_stale

    value, source, _, _ = await cache.get_or_fetch("k", fetch, ttl=60)
    assert value == {"v": 1}  # not refetched
    assert source == "cached"
    assert calls["n"] == 1


async def test_cache_stale_on_error():
    cache = ExternalAPICache()

    async def good():
        return {"v": "fresh"}

    async def bad():
        raise httpx.ConnectError("down")

    await cache.get_or_fetch("k", good, ttl=0.05)
    await asyncio.sleep(0.1)  # let the entry expire
    value, source, _, is_stale = await cache.get_or_fetch("k", bad, ttl=0.05)
    assert value == {"v": "fresh"}
    assert source == "stale"
    assert is_stale


async def test_cache_fallback_without_entry():
    cache = ExternalAPICache()

    async def bad():
        raise httpx.ConnectError("down")

    value, source, _, is_stale = await cache.get_or_fetch("k", bad, ttl=60)
    assert value is None
    assert source == "fallback"
    assert is_stale


async def test_cache_invalidate_and_is_stale():
    cache = ExternalAPICache()

    async def fetch():
        return 1

    await cache.get_or_fetch("k", fetch, ttl=60)
    assert not cache.is_stale("k")
    cache.invalidate("k")
    assert cache.get("k") is None


# ----------------------------------------------------------------------
# Weather (Open-Meteo)
# ----------------------------------------------------------------------
WEATHER_PAYLOAD = {
    "hourly": {
        "time": ["2026-12-28T09:00", "2026-12-28T10:00", "2026-12-28T11:00"],
        "temperature_2m": [28.0, 30.0, 31.0],
        "relative_humidity_2m": [60, 55, 50],
        "precipitation": [0.0, 0.0, 0.5],
        "wind_speed_10m": [10.0, 12.0, 11.0],
        "weather_code": [1, 2, 3],
        "shortwave_radiation": [100.0, 400.0, 600.0],
    }
}


async def test_weather_live_fetch():
    client = WeatherClient(client=_mock_client(_ok_handler(WEATHER_PAYLOAD)))
    result = await client.get_current_weather(CHENNAI.lat, CHENNAI.lon)
    assert result["source"] == "live"
    assert result["is_stale"] is False
    assert result["data"] is not None
    assert "temperature" in result["data"]
    assert result["fetched_at"]


async def test_weather_cached_second_call():
    mock = _mock_client(_ok_handler(WEATHER_PAYLOAD))
    client = WeatherClient(client=mock)
    await client.get_current_weather(CHENNAI.lat, CHENNAI.lon)
    result = await client.get_current_weather(CHENNAI.lat, CHENNAI.lon)
    assert result["source"] == "cached"


async def test_weather_failure_returns_fallback_never_raises():
    client = WeatherClient(client=_mock_client(_failing_handler))
    result = await client.get_current_weather(CHENNAI.lat, CHENNAI.lon)
    assert result["source"] == "fallback"
    assert result["data"] is None
    assert result["is_stale"] is True


async def test_weather_route_aggregates_points():
    mock = _mock_client(_ok_handler(WEATHER_PAYLOAD))
    client = WeatherClient(client=mock)
    result = await client.get_route_weather([CHENNAI, BENGALURU])
    assert result["source"] in ("live", "cached")
    assert len(result["points"]) == 2
    assert result["aggregate"]["temperature"] is not None


async def test_weather_forecast():
    client = WeatherClient(client=_mock_client(_ok_handler(WEATHER_PAYLOAD)))
    result = await client.get_forecast(CHENNAI.lat, CHENNAI.lon, days=2)
    assert result["source"] == "live"
    assert result["data"]["time"]


# ----------------------------------------------------------------------
# Satellite (NASA POWER)
# ----------------------------------------------------------------------
POWER_PAYLOAD = {
    "properties": {
        "parameter": {
            "ALLSKY_SFC_SW_DWN": {"20261228": 250.5},
            "T2M": {"20261228": 30.2},
            "RH": {"20261228": 55.0},
            "WS": {"20261228": 12.0},
        }
    }
}


async def test_satellite_parses_power_payload():
    client = SatelliteClient(client=_mock_client(_ok_handler(POWER_PAYLOAD)))
    result = await client.get_solar_radiation(CHENNAI.lat, CHENNAI.lon)
    assert result["source"] == "live"
    assert result["data"]["solar_radiation"] == 250.5
    assert result["data"]["temperature"] == 30.2
    assert result["data"]["humidity"] == 55.0
    assert result["data"]["wind_speed"] == 12.0


async def test_satellite_filters_missing_values():
    payload = {
        "properties": {
            "parameter": {
                "ALLSKY_SFC_SW_DWN": {"20261227": -999.0, "20261228": 200.0},
                "T2M": {"20261228": -999},
            }
        }
    }
    client = SatelliteClient(client=_mock_client(_ok_handler(payload)))
    result = await client.get_solar_radiation(CHENNAI.lat, CHENNAI.lon)
    assert result["data"]["solar_radiation"] == 200.0
    assert result["data"]["temperature"] is None


async def test_satellite_failure_fallback():
    client = SatelliteClient(client=_mock_client(_failing_handler))
    result = await client.get_solar_radiation(CHENNAI.lat, CHENNAI.lon)
    assert result["source"] == "fallback"
    assert result["data"] is None


async def test_satellite_route_data():
    client = SatelliteClient(client=_mock_client(_ok_handler(POWER_PAYLOAD)))
    result = await client.get_route_environmental_data([CHENNAI, BENGALURU])
    assert len(result["points"]) == 2
    assert result["source"] == "live"


# ----------------------------------------------------------------------
# Space weather (NOAA SWPC)
# ----------------------------------------------------------------------
SWPC_ALERTS = [
    {
        "product_id": "R55",
        "message": "R3 Radio Blackout Warning issued",
        "issue_datetime": "2026-12-28T09:00:00",
    },
    {
        "product_id": "G2",
        "message": "G2 Geomagnetic Storm Watch",
        "issue_datetime": "2026-12-28T08:00:00",
    },
]


async def test_space_weather_alerts_classified():
    client = SpaceWeatherClient(client=_mock_client(_ok_handler(SWPC_ALERTS)))
    result = await client.get_active_alerts()
    assert result["source"] == "live"
    assert result["data"]["count"] == 2
    categories = {a["category"] for a in result["data"]["alerts"]}
    assert "radio_blackout" in categories
    assert "geomagnetic" in categories


async def test_gps_risk_high_for_radio_blackout():
    client = SpaceWeatherClient(client=_mock_client(_ok_handler(SWPC_ALERTS)))
    result = await client.check_gps_disruption_risk()
    assert result["data"]["risk_level"] == "high"
    assert result["data"]["contributing_alerts"]


async def test_gps_risk_minimal_when_no_alerts():
    client = SpaceWeatherClient(client=_mock_client(_ok_handler([])))
    result = await client.check_gps_disruption_risk()
    assert result["data"]["risk_level"] == "minimal"


async def test_space_weather_failure_unknown_risk():
    client = SpaceWeatherClient(client=_mock_client(_failing_handler))
    result = await client.check_gps_disruption_risk()
    assert result["source"] == "fallback"
    assert result["data"]["risk_level"] == "unknown"


# ----------------------------------------------------------------------
# Routing (OSRM)
# ----------------------------------------------------------------------
OSRM_PAYLOAD = {
    "routes": [
        {
            "distance": 300500.0,
            "duration": 19000.0,
            "geometry": {"coordinates": [[80.27, 13.08], [77.59, 12.97]]},
        },
        {
            "distance": 315000.0,
            "duration": 20500.0,
            "geometry": {"coordinates": [[80.3, 13.1], [77.6, 12.98]]},
        },
        {
            "distance": 322000.0,
            "duration": 21000.0,
            "geometry": {"coordinates": [[80.25, 13.05], [77.55, 12.95]]},
        },
    ]
}


async def test_routing_calculates_route():
    client = RoutingClient(client=_mock_client(_ok_handler(OSRM_PAYLOAD)))
    result = await client.calculate_route(CHENNAI, BENGALURU)
    assert result["source"] == "live"
    assert result["data"]["distance_m"] == 300500.0
    assert result["data"]["duration_s"] == 19000.0
    assert result["data"]["is_fallback_geometry"] is False


async def test_routing_alternatives():
    client = RoutingClient(client=_mock_client(_ok_handler(OSRM_PAYLOAD)))
    result = await client.get_alternative_routes(CHENNAI, BENGALURU, max_alternatives=2)
    assert result["data"]["primary"]["distance_m"] == 300500.0
    assert len(result["data"]["alternatives"]) == 2


async def test_routing_falls_back_to_straight_line():
    client = RoutingClient(client=_mock_client(_failing_handler))
    result = await client.calculate_route(CHENNAI, BENGALURU)
    assert result["source"] == "fallback"
    assert result["data"]["is_fallback_geometry"] is True
    expected_km = haversine_km(CHENNAI, BENGALURU)
    # Fallback distance should approximate the great-circle distance.
    assert abs(result["data"]["distance_m"] / 1000.0 - expected_km) < 5.0
    assert result["data"]["duration_s"] > 0


async def test_routing_alternatives_fallback():
    client = RoutingClient(client=_mock_client(_failing_handler))
    result = await client.get_alternative_routes(CHENNAI, BENGALURU)
    assert result["source"] == "fallback"
    assert result["data"]["alternatives"] == []
    assert result["data"]["primary"]["is_fallback_geometry"] is True


async def test_routing_cached():
    client = RoutingClient(client=_mock_client(_ok_handler(OSRM_PAYLOAD)))
    await client.calculate_route(CHENNAI, BENGALURU)
    result = await client.calculate_route(CHENNAI, BENGALURU)
    assert result["source"] == "cached"