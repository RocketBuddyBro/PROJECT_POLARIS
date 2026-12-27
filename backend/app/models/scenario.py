"""Scenario data models."""

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class ScenarioType(str, Enum):
    """Types of disruption scenarios."""
    WEATHER = "weather"
    EQUIPMENT = "equipment"
    TAMPER = "tamper"
    DELAY = "delay"
    CONNECTIVITY = "connectivity"


class Scenario(BaseModel):
    """Disruption scenario definition."""
    id: str = Field(..., description="Unique scenario identifier")
    name: str = Field(..., description="Scenario name")
    description: str = Field(..., description="Scenario description")
    type: ScenarioType = Field(..., description="Scenario type")
    duration: int = Field(..., description="Duration in seconds")
    effects: dict = Field(..., description="Scenario effects")
    
    class Config:
        json_schema_extra = {
            "example": {
                "id": "compressor_failure",
                "name": "Refrigeration Failure",
                "description": "Compressor stops working, temperature begins rising",
                "type": "equipment",
                "duration": 300,
                "effects": {"compressor_status": "failed"}
            }
        }


class ScenarioTrigger(BaseModel):
    """Schema for triggering a scenario."""
    shipment_id: str = Field(..., description="Shipment identifier")
    scenario_id: str = Field(..., description="Scenario identifier")
    overrides: Optional[dict] = Field(None, description="Parameter overrides")