"""Simulation API routes."""

from typing import List, Optional
from fastapi import APIRouter, HTTPException

from app.models.scenario import Scenario, ScenarioTrigger

router = APIRouter()

# Placeholder scenarios
_available_scenarios = [
    {
        "id": "compressor_failure",
        "name": "Refrigeration Failure",
        "description": "Compressor stops working, temperature begins rising",
        "type": "equipment",
        "duration": 300,
        "effects": {"compressor_status": "failed"}
    },
    {
        "id": "door_open",
        "name": "Door Opening",
        "description": "Door opens, allowing warm air to enter",
        "type": "equipment",
        "duration": 60,
        "effects": {"door_state": "open"}
    },
    {
        "id": "weather_stress",
        "name": "Weather Stress",
        "description": "Extreme weather conditions along route",
        "type": "weather",
        "duration": 600,
        "effects": {"ambient_temp": 40.0}
    },
    {
        "id": "sensor_tamper",
        "name": "Sensor Tampering",
        "description": "Attacker manipulates sensor readings",
        "type": "tamper",
        "duration": 120,
        "effects": {"tamper": True}
    }
]


@router.get("/simulation/scenarios", response_model=List[Scenario])
async def list_scenarios():
    """List available disruption scenarios."""
    return [Scenario(**s) for s in _available_scenarios]


@router.post("/simulation/start")
async def start_simulation(shipment_id: str):
    """Start simulation for a shipment."""
    # Placeholder - will be implemented with simulation engine
    return {
        "status": "started",
        "shipment_id": shipment_id,
        "message": "Simulation started"
    }


@router.post("/simulation/stop")
async def stop_simulation(shipment_id: str):
    """Stop simulation for a shipment."""
    return {
        "status": "stopped",
        "shipment_id": shipment_id,
        "message": "Simulation stopped"
    }


@router.post("/simulation/scenario")
async def trigger_scenario(trigger: ScenarioTrigger):
    """Trigger a disruption scenario."""
    # Find scenario
    scenario = next((s for s in _available_scenarios if s["id"] == trigger.scenario_id), None)
    
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")
    
    # Placeholder - will be implemented with simulation engine
    return {
        "status": "triggered",
        "shipment_id": trigger.shipment_id,
        "scenario_id": trigger.scenario_id,
        "message": f"Scenario '{scenario['name']}' triggered"
    }