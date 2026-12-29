"""Simulation API routes."""

import json
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request

from app.config import settings
from app.core.auth.dependencies import require_role
from app.models.scenario import Scenario, ScenarioTrigger

router = APIRouter()

_scenario_path = next(
    (
        parent / "scenarios" / "demo_scenarios.json"
        for parent in Path(__file__).resolve().parents
        if (parent / "scenarios" / "demo_scenarios.json").exists()
    ),
    None,
)
if _scenario_path is None:
    raise FileNotFoundError("demo_scenarios.json was not found")
_available_scenarios = json.loads(_scenario_path.read_text(encoding="utf-8"))


@router.get("/simulation/scenarios", response_model=List[Scenario])
async def list_scenarios():
    """List available disruption scenarios."""
    return [Scenario(**s) for s in _available_scenarios]


@router.get("/simulation/status")
async def get_simulation_status(shipment_id: str, request: Request):
    """Report live simulation status for a shipment.

    Read-only snapshot so the dashboard can stay accurate across page
    reloads, shipment switches during signal_loss (when WebSocket frames
    are muted), and external demo resets.
    """
    runtime = request.app.state.runtime
    shipment = runtime.get_shipment(shipment_id)
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")

    state = runtime.engine.get_simulation(shipment_id)
    if state is None:
        return {
            "shipment_id": shipment_id,
            "running": False,
            "speed_multiplier": runtime.engine.speed_multiplier,
            "signal_loss_active": False,
            "route_progress": 0.0,
            "diverted": False,
        }

    return {
        "shipment_id": shipment_id,
        "running": True,
        "speed_multiplier": runtime.engine.speed_multiplier,
        "signal_loss_active": bool(getattr(state, "signal_loss", False)),
        "route_progress": float(getattr(state, "route_progress", 0.0) or 0.0),
        "diverted": bool(getattr(state, "diversion", None)),
    }


@router.post("/simulation/start")
async def start_simulation(
    shipment_id: str,
    request: Request,
    _user: dict = Depends(require_role("operator")),
):
    """Start simulation for a shipment."""
    runtime = request.app.state.runtime
    shipment = runtime.get_shipment(shipment_id)
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")

    # Idempotent start: if the simulation is already live (double-click,
    # page refresh re-issuing Start), the engine preserves the journey
    # instead of rewinding the truck to the origin. Report that honestly
    # so the UI can keep the current history/position on screen.
    already_running = runtime.engine.get_simulation(shipment_id) is not None

    # Seed the box temperature at the midpoint of the cargo's safe band so a
    # healthy shipment starts in spec. The old fixed 4.0 °C engine default sat
    # exactly on the produce band floor (4–12 °C), which tripped the spoilage
    # rule on the first tick — a critical Thermal Risk marker and a premature
    # Plan B suggestion at t=0 with no scenario involved.
    spec = shipment.holdover_spec
    initial_temp = (spec.min_temp + spec.max_temp) / 2.0
    latest_readings = runtime.list_readings(shipment_id, limit=1)
    latest_sequence_number = (
        latest_readings[0].sequence_number
        if latest_readings and latest_readings[0].sequence_number is not None
        else 0
    )

    runtime.engine.start_simulation(
        shipment,
        initial_temp=initial_temp,
        initial_sequence_number=latest_sequence_number,
    )
    return {
        "status": "already_running" if already_running else "started",
        "shipment_id": shipment_id,
        "message": (
            "Simulation already running — journey preserved"
            if already_running
            else "Simulation started"
        ),
    }


@router.post("/simulation/stop")
async def stop_simulation(
    shipment_id: str,
    request: Request,
    _user: dict = Depends(require_role("operator")),
):
    """Stop simulation for a shipment."""
    request.app.state.runtime.engine.stop_simulation(shipment_id)
    return {
        "status": "stopped",
        "shipment_id": shipment_id,
        "message": "Simulation stopped"
    }


@router.post("/simulation/fast-forward")
async def fast_forward_simulation(
    shipment_id: str,
    request: Request,
    _user: dict = Depends(require_role("operator")),
):
    """Fast-forward an active demo simulation to its destination."""
    if not settings.demo_mode:
        raise HTTPException(
            status_code=403,
            detail="Fast-forward requires DEMO_MODE=true",
        )

    runtime = request.app.state.runtime
    if not runtime.get_shipment(shipment_id):
        raise HTTPException(status_code=404, detail="Shipment not found")

    state = runtime.engine.fast_forward_simulation(shipment_id)
    if state is None:
        raise HTTPException(
            status_code=409,
            detail="Start the shipment simulation before fast-forwarding",
        )

    runtime.append_audit_entry(
        event_type="demo_journey_fast_forwarded",
        shipment_id=shipment_id,
        data={"route_progress": state.route_progress},
    )
    return {
        "status": "arriving",
        "shipment_id": shipment_id,
        "route_progress": state.route_progress,
        "message": "Demo journey fast-forwarded to the destination",
    }


@router.post("/simulation/speed")
async def set_simulation_speed(
    multiplier: float,
    request: Request,
    _user: dict = Depends(require_role("operator")),
):
    """Set the demo journey speed multiplier (1x–1000x)."""
    if not settings.demo_mode:
        raise HTTPException(
            status_code=403,
            detail="Journey speed control requires DEMO_MODE=true",
        )
    clamped = max(1.0, min(1000.0, float(multiplier)))
    request.app.state.runtime.engine.speed_multiplier = clamped
    return {
        "status": "updated",
        "speed_multiplier": clamped,
        "message": f"Journey speed set to {int(round(clamped))}x",
    }


@router.post("/simulation/scenario")
async def trigger_scenario(
    trigger: ScenarioTrigger,
    request: Request,
    _user: dict = Depends(require_role("operator")),
):
    """Trigger a disruption scenario."""
    # Find scenario
    scenario = next((s for s in _available_scenarios if s["id"] == trigger.scenario_id), None)
    
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")
    
    runtime = request.app.state.runtime
    if not runtime.get_shipment(trigger.shipment_id):
        raise HTTPException(status_code=404, detail="Shipment not found")

    effects = dict(scenario["effects"])
    if trigger.overrides:
        effects.update(trigger.overrides)

    try:
        active_scenario = runtime.engine.apply_scenario(
            shipment_id=trigger.shipment_id,
            scenario_id=trigger.scenario_id,
            duration=scenario["duration"],
            effects=effects,
        )
    except ValueError as exc:
        # No live simulation to disrupt (scenario clicked before Start, or
        # after Stop): report an honest 409 instead of leaking a 500.
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await runtime.broadcast_simulation_event(
        {
            "timestamp": active_scenario.start_time.isoformat(),
            "shipment_id": trigger.shipment_id,
            "scenario_id": trigger.scenario_id,
            "status": "triggered",
        }
    )
    return {
        "status": "triggered",
        "shipment_id": trigger.shipment_id,
        "scenario_id": trigger.scenario_id,
        "message": f"Scenario '{scenario['name']}' triggered"
    }