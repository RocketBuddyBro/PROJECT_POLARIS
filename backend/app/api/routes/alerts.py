"""Alert API routes."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.auth.dependencies import require_role
from app.models.alert import Alert, AlertAcknowledge

router = APIRouter()


@router.get("/alerts", response_model=List[Alert])
async def list_alerts(request: Request, shipment_id: Optional[str] = None):
    """List active alerts."""
    return request.app.state.runtime.list_alerts(shipment_id)


@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: str,
    ack: AlertAcknowledge,
    request: Request,
    _user: dict = Depends(require_role("operator")),
):
    """Acknowledge an alert."""
    try:
        request.app.state.runtime.acknowledge_alert(
            alert_id,
            ack.acknowledged_by,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    return {
        "status": "acknowledged",
        "alert_id": alert_id,
        "acknowledged_by": ack.acknowledged_by
    }