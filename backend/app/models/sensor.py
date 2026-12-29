"""Sensor reading data models."""

from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field

from app.models.shipment import Location


class CompressorStatus(str, Enum):
    """Refrigeration compressor status."""
    WORKING = "working"
    OFF = "off"
    DEGRADED = "degraded"
    FAILED = "failed"


class DoorState(str, Enum):
    """Door state."""
    OPEN = "open"
    CLOSED = "closed"


class SensorReading(BaseModel):
    """Sensor reading from a shipment."""
    reading_id: str = Field(..., description="Unique reading identifier")
    shipment_id: str = Field(..., description="Shipment identifier")
    timestamp: datetime = Field(..., description="Reading timestamp")
    temperature: float = Field(..., ge=-50, le=50, description="Temperature (Â°C)")
    humidity: float = Field(..., ge=0, le=100, description="Humidity (%)")
    door_state: DoorState = Field(default=DoorState.CLOSED)
    compressor_status: CompressorStatus = Field(default=CompressorStatus.WORKING)
    location: Location = Field(..., description="Current location")
    signature: Optional[str] = Field(None, description="HMAC signature")
    trust_score: Optional[int] = Field(None, ge=0, le=100, description="Trust score (0-100)")
    sequence_number: Optional[int] = Field(None, description="Sequence number for replay detection")
    route_progress: Optional[float] = Field(
        None, ge=0, le=1, description="Fraction of the route distance completed"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "reading_id": "read-20241227-103000",
                "shipment_id": "VAC-2024-001",
                "timestamp": "2024-12-27T10:30:00Z",
                "temperature": 4.2,
                "humidity": 65.0,
                "door_state": "closed",
                "compressor_status": "working",
                "location": {"lat": 13.0827, "lon": 80.2707},
                "signature": "abc123...",
                "trust_score": 95,
                "sequence_number": 1
            }
        }


class SensorReadingCreate(BaseModel):
    """Schema for creating a sensor reading."""
    shipment_id: str
    temperature: float
    humidity: float
    door_state: DoorState = DoorState.CLOSED
    compressor_status: CompressorStatus = CompressorStatus.WORKING
    location: Location
