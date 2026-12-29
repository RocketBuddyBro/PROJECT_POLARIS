"""Alert data models."""

from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field

from app.models.shipment import Location


class AlertType(str, Enum):
    """Types of alerts."""
    SPOILAGE_RISK = "spoilage_risk"
    ANOMALY = "anomaly"
    TAMPER_DETECTED = "tamper_detected"
    OFFLINE = "offline"
    EQUIPMENT_FAILURE = "equipment_failure"
    ENVIRONMENTAL_RISK = "environmental_risk"


class AlertSeverity(str, Enum):
    """Alert severity levels."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Alert(BaseModel):
    """Alert model."""
    alert_id: str = Field(..., description="Unique alert identifier")
    shipment_id: str = Field(..., description="Shipment identifier")
    type: AlertType = Field(..., description="Alert type")
    severity: AlertSeverity = Field(..., description="Alert severity")
    message: str = Field(..., description="Alert message")
    recommended_action: Optional[str] = Field(None, description="Recommended action")
    timestamp: datetime = Field(..., description="Alert timestamp")
    acknowledged: bool = Field(default=False, description="Whether alert is acknowledged")
    acknowledged_at: Optional[datetime] = Field(None, description="Acknowledgment timestamp")
    evidence: Optional[dict] = Field(None, description="Supporting evidence")
    incident_location: Optional[Location] = Field(
        None, description="Location of the sensor reading that triggered the alert"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "alert_id": "alert-20241227-103500",
                "shipment_id": "VAC-2024-001",
                "type": "spoilage_risk",
                "severity": "high",
                "message": "Temperature exceeded 8°C for 45 minutes. Spoilage risk: 85%.",
                "recommended_action": "Reroute to nearest cold depot: Mumbai Central (12 km)",
                "timestamp": "2024-12-27T10:35:00Z",
                "acknowledged": False
            }
        }


class AlertAcknowledge(BaseModel):
    """Schema for acknowledging an alert."""
    acknowledged_by: str = Field(..., description="User acknowledging the alert")