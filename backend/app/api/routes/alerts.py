"""Alert API routes."""

from typing import List, Optional
from fastapi import APIRouter, HTTPException

from app.models.alert import Alert, AlertAcknowledge

router = APIRouter()

# In-memory storage for now
_alerts: dict = {}


@router.get("/alerts", response_model=List[Alert])
async def list_alerts(shipment_id: Optional[str] = None):
    """List active alerts."""
    alerts = list(_alerts.values())
    
    if shipment_id:
        alerts = [a for a in alerts if a.shipment_id == shipment_id]
    
    return alerts


@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(alert_id: str, ack: AlertAcknowledge):
    """Acknowledge an alert."""
    if alert_id not in _alerts:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert = _alerts[alert_id]
    alert.acknowledged = True
    alert.acknowledged_at = datetime.utcnow()
    
    return {
        "status": "acknowledged",
        "alert_id": alert_id,
        "acknowledged_by": ack.acknowledged_by
    }