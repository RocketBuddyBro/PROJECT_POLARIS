"""Environmental risk assessment for routes and current positions.

Consumes weather/space-weather payloads (plain dicts, as produced by the
external clients) and translates them into an explainable risk level with
contributing factors and recommendations. No network access here — the
assessor is pure logic, so it is trivially testable.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.models.shipment import Location


@dataclass(frozen=True)
class EnvironmentalRisk:
    """Explainable environmental risk assessment."""

    level: str  # "low" | "medium" | "high" | "critical"
    factors: List[str]
    recommendations: List[str]
    confidence: float  # 0-1


# Documented thresholds.
_EXTREME_HEAT_C = 35.0
_EXTREME_COLD_C = -10.0
_HEAVY_RAIN_MM_H = 10.0
_HIGH_WIND_KMH = 50.0
_HIGH_SOLAR_W_M2 = 600.0

_LEVEL_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


class EnvironmentalRiskAssessor:
    """Assess environmental risk from weather + space-weather data."""

    def assess_current_risk(
        self,
        location: Location,
        weather: Optional[Dict[str, Any]],
        space_weather: Optional[Dict[str, Any]] = None,
    ) -> EnvironmentalRisk:
        """Assess risk at a single location from a weather payload.

        ``weather`` is a dict with optional ``data`` containing
        ``temperature``, ``humidity``, ``precipitation``, ``wind_speed``,
        ``shortwave_radiation`` (as returned by ``WeatherClient``), plus
        ``source``/``is_stale`` provenance.
        """
        factors: List[str] = []
        recommendations: List[str] = []
        rank = 0

        data = (weather or {}).get("data") or {}
        source = (weather or {}).get("source", "fallback")

        if not data:
            return EnvironmentalRisk(
                level="low",
                factors=["No environmental data available for assessment."],
                recommendations=[
                    "Environmental feed unavailable; treat route conditions as unknown."
                ],
                confidence=0.2,
            )

        temperature = data.get("temperature")
        precipitation = data.get("precipitation")
        wind_speed = data.get("wind_speed")
        solar = data.get("shortwave_radiation")

        if isinstance(temperature, (int, float)):
            if temperature >= _EXTREME_HEAT_C:
                rank = max(rank, _LEVEL_RANK["high"])
                factors.append(
                    f"Extreme heat: {temperature:.0f}°C ambient (threshold "
                    f"{_EXTREME_HEAT_C:.0f}°C) increases container heat load."
                )
                recommendations.append(
                    "Verify refrigeration capacity is adequate for extreme ambient heat."
                )
            elif temperature <= _EXTREME_COLD_C:
                rank = max(rank, _LEVEL_RANK["medium"])
                factors.append(
                    f"Extreme cold: {temperature:.0f}°C ambient risks freezing "
                    f"cargo near the lower band edge."
                )
                recommendations.append("Monitor for freeze excursions on chilled cargo.")

        if isinstance(precipitation, (int, float)) and precipitation >= _HEAVY_RAIN_MM_H:
            rank = max(rank, _LEVEL_RANK["medium"])
            factors.append(
                f"Heavy precipitation: {precipitation:.1f} mm/h may delay transit "
                f"and stress door seals."
            )
            recommendations.append("Plan for possible transit delays; check door sealing.")

        if isinstance(wind_speed, (int, float)) and wind_speed >= _HIGH_WIND_KMH:
            rank = max(rank, _LEVEL_RANK["medium"])
            factors.append(
                f"High wind: {wind_speed:.0f} km/h increases convective heat load "
                f"and fuel/energy consumption."
            )
            recommendations.append("Account for increased heat load in holdover estimates.")

        if isinstance(solar, (int, float)) and solar >= _HIGH_SOLAR_W_M2:
            rank = max(rank, _LEVEL_RANK["medium"])
            factors.append(
                f"High solar radiation: {solar:.0f} W/m² adds radiant heat load "
                f"to container walls."
            )
            recommendations.append("Prefer shaded routing or reduce solar exposure where possible.")

        # Space weather → GNSS/telemetry resilience risk.
        gps_risk = self._gps_disruption_level(space_weather)
        if gps_risk and _LEVEL_RANK.get(gps_risk, 0) > rank:
            rank = _LEVEL_RANK[gps_risk]
        if gps_risk and gps_risk != "minimal":
            factors.append(
                f"Space weather: GNSS disruption risk is {gps_risk} — "
                f"positioning/telemetry continuity may degrade."
            )
            recommendations.append(
                "Enable inertial/dead-reckoning fallbacks for positioning; "
                "queue telemetry for replay during signal loss."
            )

        if not factors:
            factors.append("Environmental conditions within normal operating range.")
            recommendations.append("No environmental intervention required.")

        # Confidence drops with data staleness.
        confidence = 0.85
        if source == "cached":
            confidence = 0.75
        elif source == "stale":
            confidence = 0.5
        elif source == "fallback":
            confidence = 0.2

        return EnvironmentalRisk(
            level=self._rank_to_level(rank),
            factors=factors,
            recommendations=recommendations,
            confidence=confidence,
        )

    def assess_route_risk(
        self,
        route: List[Location],
        route_weather: Optional[Dict[str, Any]],
        space_weather: Optional[Dict[str, Any]] = None,
    ) -> EnvironmentalRisk:
        """Assess risk along a route from a ``WeatherClient.get_route_weather`` payload.

        Uses the aggregate block when present; falls back to the worst
        per-point values.
        """
        if not route:
            return EnvironmentalRisk(
                level="low",
                factors=["Route is empty; nothing to assess."],
                recommendations=[],
                confidence=0.1,
            )

        aggregate = (route_weather or {}).get("aggregate")
        points = (route_weather or {}).get("points") or []

        if not aggregate and not points:
            return EnvironmentalRisk(
                level="low",
                factors=["No route weather data available for assessment."],
                recommendations=[
                    "Weather feed unavailable; treat route conditions as unknown."
                ],
                confidence=0.2,
            )

        # Build a synthetic "current" payload from the aggregate (or worst
        # point) and reuse the point assessor.
        if aggregate:
            merged = {"data": aggregate, "source": (route_weather or {}).get("source", "live")}
        else:
            worst = max(
                points,
                key=lambda p: self._point_severity(p.get("data") or {}),
                default={},
            )
            merged = {
                "data": worst.get("data") or {},
                "source": worst.get("source", (route_weather or {}).get("source", "live")),
            }

        risk = self.assess_current_risk(route[0], merged, space_weather)

        # Route-level note: staleness of any point caps confidence.
        if (route_weather or {}).get("is_stale"):
            risk = EnvironmentalRisk(
                level=risk.level,
                factors=risk.factors + ["Some route weather points are stale."],
                recommendations=risk.recommendations,
                confidence=round(risk.confidence * 0.8, 2),
            )
        return risk

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _gps_disruption_level(space_weather: Optional[Dict[str, Any]]) -> Optional[str]:
        data = (space_weather or {}).get("data") or {}
        level = data.get("risk_level")
        if level in ("high", "medium", "low", "minimal"):
            return level
        return None

    @staticmethod
    def _rank_to_level(rank: int) -> str:
        for level, value in _LEVEL_RANK.items():
            if value == rank:
                return level
        return "low"

    @staticmethod
    def _point_severity(data: Dict[str, Any]) -> float:
        """Numeric severity of a single point's data for worst-point selection."""
        score = 0.0
        temp = data.get("temperature")
        if isinstance(temp, (int, float)):
            if temp >= _EXTREME_HEAT_C:
                score += 3.0
            elif temp >= 30.0:
                score += 1.0
        precip = data.get("precipitation")
        if isinstance(precip, (int, float)) and precip >= _HEAVY_RAIN_MM_H:
            score += 2.0
        wind = data.get("wind_speed")
        if isinstance(wind, (int, float)) and wind >= _HIGH_WIND_KMH:
            score += 2.0
        solar = data.get("shortwave_radiation")
        if isinstance(solar, (int, float)) and solar >= _HIGH_SOLAR_W_M2:
            score += 1.5
        return score