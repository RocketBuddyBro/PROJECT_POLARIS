"""Intelligence & environmental API routes (Phase 3 + Phase 4 + Patch #7).

- GET  /api/shipments/{id}/risk             — latest correlated risk assessment
- GET  /api/shipments/{id}/recommendations  — recommended action + cited evidence
- GET  /api/shipments/{id}/reroute-options  — current vs alternative routes (Phase 4)
- POST /api/shipments/{id}/reroute          — execute a Plan B diversion (Patch #7)
- GET  /api/environmental/route/{id}        — route weather + space weather + risk

All external data carries provenance (source / fetched_at / is_stale) and
degrades gracefully when feeds are unavailable.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.auth.dependencies import require_role
from app.core.intelligence.environmental import EnvironmentalRiskAssessor
from app.core.logistics.depots import (
    find_depot_by_name,
    find_nearest_depot,
    load_depots,
)
from app.models.alert import AlertType
from app.models.reroute import RerouteRequest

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


@router.post("/shipments/{shipment_id}/reroute")
async def reroute_shipment(
    shipment_id: str,
    request: Request,
    body: Optional[RerouteRequest] = None,
    _user: dict = Depends(require_role("operator")),
):
    """Execute a Plan B diversion for a live shipment (Patch #7).

    ``nearest_depot`` diverts to the closest cold depot — haversine from
    the live truck GPS position, falling back to the shipment origin —
    optionally naming a specific facility via ``depot_name``.
    ``alternative_route`` re-paths from the truck position to the
    original destination.

    The live simulation's route polyline is spliced in place (the truck
    keeps its position and crawls toward the new target), the diversion
    is persisted on the shipment record, and a ``route_diverted`` entry
    is appended to the hash-chained audit log. Requires the ``operator``
    role when ``AUTH_ENABLED=true`` (pass-through otherwise, like the
    other simulation control routes).
    """
    runtime = request.app.state.runtime
    shipment = runtime.get_shipment(shipment_id)
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found")

    state = runtime.engine.get_simulation(shipment_id)
    if state is None:
        raise HTTPException(
            status_code=409,
            detail="Simulation is not running for this shipment",
        )

    target_type = body.target_type if body else "nearest_depot"

    # Anchor for depot selection: live truck GPS, else the origin.
    anchor = state.location or shipment.origin

    depots = load_depots()
    if target_type == "nearest_depot":
        if body and body.depot_name:
            depot = find_depot_by_name(depots, body.depot_name)
            if depot is None:
                raise HTTPException(
                    status_code=404, detail=f"Depot not found: {body.depot_name}"
                )
        else:
            depot = find_nearest_depot(depots, anchor.lat, anchor.lon)
        if depot is None:
            raise HTTPException(
                status_code=503, detail="No cold depots available for diversion"
            )
        target_lat, target_lon = depot["latitude"], depot["longitude"]
        target_name = depot["name"]
        coordinate_status = depot.get("coordinate_status") or "unverified"
    else:  # alternative_route — re-path to the original destination.
        target_lat = shipment.destination.lat
        target_lon = shipment.destination.lon
        target_name = shipment.destination.name or "Original destination"
        coordinate_status = "verified"

    result = await runtime.engine.divert_to(
        shipment_id, target_lat, target_lon, target_name
    )
    if result is None:
        # Race: the simulation stopped between the check and the splice.
        raise HTTPException(
            status_code=409,
            detail="Simulation is not running for this shipment",
        )

    # Persist the diversion on the shipment record (additive key; the
    # Shipment response model simply ignores it). A demo reset wipes it
    # together with the rest of the seeded state.
    shipment_data = runtime.store.get_shipment(shipment_id)
    if shipment_data is not None:
        shipment_data["diversion"] = {
            "target_type": target_type,
            "target_name": target_name,
            "target_coords": {"lat": target_lat, "lon": target_lon},
            "from_location": result["from_location"],
            "distance_km": result["distance_km"],
            "coordinate_status": coordinate_status,
            "diverted_at": datetime.now(timezone.utc).isoformat(),
        }
        runtime.store.save_shipment(shipment_data)

    # Audit: hash-chained, with the triggering alert context when present.
    active_types = sorted(
        {
            alert.type.value
            for alert in runtime.list_alerts(shipment_id)
            if not alert.acknowledged
            and alert.type
            in (
                AlertType.EQUIPMENT_FAILURE,
                AlertType.TAMPER_DETECTED,
                AlertType.SPOILAGE_RISK,
            )
        }
    )
    reason = "plan_b_manual_diversion"
    if active_types:
        reason += f" ({', '.join(active_types)} active)"
    entry = runtime.append_audit_entry(
        event_type="route_diverted",
        shipment_id=shipment_id,
        data={
            "from_location": result["from_location"],
            "target_name": target_name,
            "target_coords": {"lat": target_lat, "lon": target_lon},
            "distance_km": result["distance_km"],
            "reason": reason,
            "coordinate_status": coordinate_status,
        },
    )

    return {
        "shipment_id": shipment_id,
        "diverted_to": target_name,
        "target_type": target_type,
        "distance_km": result["distance_km"],
        "duration_min": result["duration_min"],
        "coordinates": result["coordinates"],
        "from_location": result["from_location"],
        "target_coords": {"lat": target_lat, "lon": target_lon},
        "coordinate_status": coordinate_status,
        "provenance": result["provenance"],
        "audit_entry_id": entry.entry_id,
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