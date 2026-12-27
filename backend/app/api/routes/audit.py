"""Audit API routes."""

from typing import List, Optional
from fastapi import APIRouter, Request

from app.models.audit import AuditEntry, AuditVerification

router = APIRouter()


@router.get("/audit/log", response_model=List[AuditEntry])
async def get_audit_log(
    request: Request,
    shipment_id: Optional[str] = None,
    limit: int = 50
):
    """Get audit trail entries."""
    entries = request.app.state.runtime.list_audit_entries(limit=100000)
    if shipment_id:
        entries = [entry for entry in entries if entry.shipment_id == shipment_id]
    return entries[-limit:]


@router.get("/audit/verify", response_model=AuditVerification)
async def verify_audit_chain(request: Request):
    """Verify audit chain integrity."""
    return request.app.state.runtime.verify_audit_chain()