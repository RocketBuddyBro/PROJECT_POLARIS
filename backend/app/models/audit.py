"""Audit log data models."""

from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field


class AuditEntry(BaseModel):
    """Hash-chained audit log entry."""
    entry_id: str = Field(..., description="Unique entry identifier")
    timestamp: datetime = Field(..., description="Entry timestamp")
    event_type: str = Field(..., description="Event type")
    shipment_id: Optional[str] = Field(None, description="Shipment identifier (if applicable)")
    data: dict = Field(..., description="Event data")
    previous_hash: Optional[str] = Field(None, description="Hash of previous entry")
    hash: str = Field(..., description="SHA-256 hash of this entry")
    
    class Config:
        json_schema_extra = {
            "example": {
                "entry_id": "audit-20241227-103000",
                "timestamp": "2024-12-27T10:30:00Z",
                "event_type": "sensor_reading",
                "shipment_id": "VAC-2024-001",
                "data": {"temperature": 4.2, "humidity": 65},
                "previous_hash": "def456...",
                "hash": "ghi789..."
            }
        }


class AuditVerification(BaseModel):
    """Audit chain verification result."""
    valid: bool = Field(..., description="Whether chain is valid")
    entries_checked: int = Field(..., description="Number of entries checked")
    broken_at: Optional[int] = Field(None, description="Index of broken entry (if any)")
    reason: Optional[str] = Field(None, description="Reason for failure (if any)")