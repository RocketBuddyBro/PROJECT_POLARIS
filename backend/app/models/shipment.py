"""Shipment data models."""

from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class CargoType(str, Enum):
    """Types of cargo for cold-chain shipments."""
    VACCINE = "vaccine"
    BIOLOGICS = "biologics"
    DAIRY = "dairy"
    PRODUCE = "produce"
    FROZEN = "frozen"


class ShipmentStatus(str, Enum):
    """Shipment status values."""
    PENDING = "pending"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    ALERT = "alert"
    CANCELLED = "cancelled"


class Location(BaseModel):
    """Geographic location."""
    lat: float = Field(..., ge=-90, le=90, description="Latitude")
    lon: float = Field(..., ge=-180, le=180, description="Longitude")
    name: Optional[str] = Field(None, description="Location name")


class HoldoverSpec(BaseModel):
    """Holdover specifications for cargo."""
    min_temp: float = Field(..., description="Minimum safe temperature (°C)")
    max_temp: float = Field(..., description="Maximum safe temperature (°C)")
    max_excursion_time: int = Field(..., description="Maximum time outside range (seconds)")
    freeze_threshold: Optional[float] = Field(None, description="Freeze threshold (°C)")


class Shipment(BaseModel):
    """Cold-chain shipment model."""
    shipment_id: str = Field(..., description="Unique shipment identifier")
    cargo_type: CargoType = Field(..., description="Type of cargo")
    origin: Location = Field(..., description="Origin location")
    destination: Location = Field(..., description="Destination location")
    route: list[Location] = Field(default_factory=list, description="Route waypoints")
    holdover_spec: HoldoverSpec = Field(..., description="Holdover specifications")
    status: ShipmentStatus = Field(default=ShipmentStatus.PENDING)
    started_at: Optional[datetime] = Field(None, description="Shipment start time")
    estimated_arrival: Optional[datetime] = Field(None, description="Estimated arrival time")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    class Config:
        json_schema_extra = {
            "example": {
                "shipment_id": "VAC-2024-001",
                "cargo_type": "vaccine",
                "origin": {"lat": 13.0827, "lon": 80.2707, "name": "Chennai Depot"},
                "destination": {"lat": 19.0760, "lon": 72.8777, "name": "Mumbai Depot"},
                "route": [],
                "holdover_spec": {
                    "min_temp": 2.0,
                    "max_temp": 8.0,
                    "max_excursion_time": 3600
                },
                "status": "in_transit",
                "started_at": "2024-12-27T08:00:00Z",
                "estimated_arrival": "2024-12-27T18:00:00Z"
            }
        }


class ShipmentCreate(BaseModel):
    """Schema for creating a new shipment."""
    shipment_id: str
    cargo_type: CargoType
    origin: Location
    destination: Location
    holdover_spec: HoldoverSpec
    estimated_arrival: Optional[datetime] = None


class ShipmentUpdate(BaseModel):
    """Schema for updating a shipment."""
    status: Optional[ShipmentStatus] = None
    estimated_arrival: Optional[datetime] = None