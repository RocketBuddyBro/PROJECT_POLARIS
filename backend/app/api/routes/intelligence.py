"""Intelligence & environmental API routes (Phase 3 + Phase 4).

- GET /api/shipments/{id}/risk             — latest correlated risk assessment
- GET /api/shipments/{id}/recommendations  — recommended action + cited evidence
- GET /api/shipments/{id}/reroute-options  — current vs alternative routes (Phase 4)
- GET /api/environmental/route/{id}        — route weather + space weather + risk

All external data carries provenance (source / fetched_at / is_stale) and
degrades gracefully when feeds are unavailable.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

from app.core.intelligence.environmental import EnvironmentalRiskAssessor

router = APIRouter()

# Upper bound for the reroute-options query parameter.
_MAX_REROUTE_ALTERNATIVES = 5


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


def _route_summary(route_data: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a RoutingClient route dict for the API response."""
    distance_km = round((route_data.get("distance_m") or 0.0) / 1000.0, 2)
    duration_s = route_data.get("duration_s") or 0.0
    return {
        "distance_km": distance_km,
        "duration_min": round(duration_s / 60.0, 1),
        "coordinates": route_data.get("coordinates") or [],
    }


@router.get("/shipments/{shipment_id}/reroute-options")
async def get_reroute_options(
    shipment_id: str,
    request: Request,
    max_alternatives: int = 2,
):
    """Current route vs alternative routes for a shipment (Phase 4).

    Compares the primary driving route against OSRM alternatives with
    distance/time deltas, so operators can evaluate a reroute when the
    intelligence engine flags high/critical risk. Consumes the existing
    ``RoutingClient`` (great-circle fallback when OSRM is unreachable);
    the response always carries provenance metadata.
    """
    runtime = request.app.state.runtime
    shipment = runtime.get_shipment(shipment_id)
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found")

    routing_client = getattr(request.app.state, "routing_client", None)
    if routing_client is None:
        raise HTTPException(
            status_code=503, detail="Routing client not configured"
        )

    max_alternatives = max(0, min(max_alternatives, _MAX_REROUTE_ALTERNATIVES))
    result = await routing_client.get_alternative_routes(
        shipment.origin, shipment.destination, max_alternatives=max_alternatives
    )

    data = result.get("data") or {}
    primary = data.get("primary") or {}
    alternatives_raw: List[Dict[str, Any]] = data.get("alternatives") or []

    current = _route_summary(primary)
    alternatives: List[Dict[str, Any]] = []
    for index, alt in enumerate(alternatives_raw, start=1):
        summary = _route_summary(alt)
        alternatives.append(
            {
                "index": index,
                **summary,
                "distance_delta_km": round(
                    summary["distance_km"] - current["distance_km"], 2
                ),
                "duration_delta_min": round(
                    summary["duration_min"] - current["duration_min"], 1
                ),
            }
        )

    provenance: Dict[str, Any] = {
        "source": result.get("source"),
        "fetched_at": result.get("fetched_at"),
        "is_stale": result.get("is_stale"),
    }
    if result.get("error"):
        provenance["error"] = result["error"]

    return {
        "shipment_id": shipment_id,
        "origin": {
            "lat": shipment.origin.lat,
            "lon": shipment.origin.lon,
            "name": shipment.origin.name,
        },
        "destination": {
            "lat": shipment.destination.lat,
            "lon": shipment.destination.lon,
            "name": shipment.destination.name,
        },
        "current_route": current,
        "alternatives": alternatives,
        "max_alternatives_requested": max_alternatives,
        "provenance": provenance,
    }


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