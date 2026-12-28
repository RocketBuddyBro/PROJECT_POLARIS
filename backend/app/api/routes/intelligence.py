"""Intelligence & environmental API routes (Phase 3).

- GET /api/shipments/{id}/risk           — latest correlated risk assessment
- GET /api/shipments/{id}/recommendations — recommended action + cited evidence
- GET /api/environmental/route/{id}      — route weather + space weather + risk

All external data carries provenance (source / fetched_at / is_stale) and
degrades gracefully when feeds are unavailable.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request

from app.core.intelligence.environmental import EnvironmentalRiskAssessor

router = APIRouter()


def _unavailable(reason: str) -> Dict[str, Any]:
    """Fallback-shaped payload when a feed client is not configured."""
    return {
        "source": "fallback",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "is_stale": True,
        "data": None,
        "error": reason,
    }


@router.get("/shipments/{shipment_id}/risk")
async def get_shipment_risk(shipment_id: str, request: Request):
    """Latest intelligence assessment for a shipment."""
    runtime = request.app.state.runtime
    if runtime.get_shipment(shipment_id) is None:
        raise HTTPException(status_code=404, detail="Shipment not found")

    assessment = runtime.get_risk_assessment(shipment_id)
    if assessment is None:
        raise HTTPException(
            status_code=404,
            detail="No risk assessment yet — no telemetry has been processed "
                   "for this shipment.",
        )
    return assessment.to_dict()


@router.get("/shipments/{shipment_id}/recommendations")
async def get_shipment_recommendations(shipment_id: str, request: Request):
    """Recommended action with citable evidence factors."""
    runtime = request.app.state.runtime
    if runtime.get_shipment(shipment_id) is None:
        raise HTTPException(status_code=404, detail="Shipment not found")

    recommendations = runtime.get_recommendations(shipment_id)
    if recommendations is None:
        raise HTTPException(
            status_code=404,
            detail="No recommendations yet — no telemetry has been processed "
                   "for this shipment.",
        )
    return recommendations


@router.get("/environmental/route/{shipment_id}")
async def get_route_environmental(shipment_id: str, request: Request):
    """Environmental intelligence for a shipment's route.

    Fetches route weather (Open-Meteo) and space-weather GPS risk (NOAA
    SWPC) on demand, with caching and graceful fallback. Responses always
    include provenance metadata.
    """
    runtime = request.app.state.runtime
    shipment = runtime.get_shipment(shipment_id)
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found")

    route = shipment.route if shipment.route else [shipment.origin, shipment.destination]

    weather_client = getattr(request.app.state, "weather_client", None)
    space_client = getattr(request.app.state, "space_weather_client", None)

    weather: Dict[str, Any] = (
        await weather_client.get_route_weather(route)
        if weather_client is not None
        else _unavailable("weather client not configured")
    )
    space_weather: Dict[str, Any] = (
        await space_client.check_gps_disruption_risk()
        if space_client is not None
        else _unavailable("space weather client not configured")
    )

    assessor = EnvironmentalRiskAssessor()
    risk = assessor.assess_route_risk(route, weather, space_weather)

    return {
        "shipment_id": shipment_id,
        "route": [
            {"lat": point.lat, "lon": point.lon, "name": point.name}
            for point in route
        ],
        "weather": weather,
        "space_weather": space_weather,
        "environmental_risk": {
            "level": risk.level,
            "factors": risk.factors,
            "recommendations": risk.recommendations,
            "confidence": risk.confidence,
        },
    }