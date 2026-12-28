"""Configuration management for POLARIS."""

from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application configuration."""
    
    # App
    app_name: str = "POLARIS"
    app_version: str = "0.1.0"
    debug: bool = False
    api_v1_prefix: str = "/api"
    
    # Security
    secret_key: str = "change-this-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # Auth (Phase 4) — demo-safe default: control endpoints stay open
    # until AUTH_ENABLED=true; then bearer tokens + roles are enforced.
    auth_enabled: bool = False
    jwt_secret: str = "change-this-jwt-secret"
    access_token_ttl_seconds: int = 3600
    
    # HMAC
    telemetry_signing_key: str = "change-this-telemetry-key"
    hmac_secret: str = "change-this-telemetry-key"
    hmac_algorithm: str = "sha256"
    
    # Database
    database_url: str = "sqlite:///./polaris.db"
    
    # Simulation
    simulation_update_interval: float = 2.0  # seconds
    simulation_tick_rate: float = 0.5  # physics time step (seconds)
    
    # External APIs
    open_meteo_base_url: str = "https://api.open-meteo.com/v1"
    nasa_power_base_url: str = "https://power.larc.nasa.gov/api/temporal"
    noaa_swpc_base_url: str = "https://services.swpc.noaa.gov/products"
    osrm_base_url: str = "https://router.project-osrm.org"
    tomtom_api_key: Optional[str] = None
    external_api_timeout: float = 10.0  # seconds, per external HTTP request

    # Cache TTLs (seconds)
    weather_cache_ttl: int = 600  # 10 minutes
    traffic_cache_ttl: int = 120  # 2 minutes
    satellite_cache_ttl: int = 3600  # 1 hour
    routing_cache_ttl: int = 300  # 5 minutes
    space_weather_cache_ttl: int = 3600  # 1 hour

    # Intelligence & security tuning
    physics_tolerance: float = 2.5  # °C deviation allowed before physics contradiction
    replay_gap_threshold: int = 10  # sequence gaps larger than this flag possible packet loss
    anomaly_window: int = 50  # readings kept for statistical anomaly baselines

    # Outbound alert webhooks (optional — never crash if unconfigured/unreachable)
    discord_webhook_url: Optional[str] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    webhook_cooldown_seconds: int = 60
    webhook_timeout_seconds: float = 5.0

    # Demo mode
    demo_mode: bool = False
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()