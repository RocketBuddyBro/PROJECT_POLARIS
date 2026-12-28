"""External data source adapters (weather, satellite, space weather, routing)."""

from app.core.external.cache import CacheEntry, ExternalAPICache
from app.core.external.weather import WeatherClient
from app.core.external.satellite import SatelliteClient
from app.core.external.space_weather import SpaceWeatherClient
from app.core.external.routing import RoutingClient, haversine_km

__all__ = [
    "CacheEntry",
    "ExternalAPICache",
    "WeatherClient",
    "SatelliteClient",
    "SpaceWeatherClient",
    "RoutingClient",
    "haversine_km",
]