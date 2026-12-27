"""Audit API routes."""

from typing import List, Optional
from fastapi import APIRouter, HTTPException

from app.models.audit import AuditEntry, AuditVerification

router = APIRouter()

# Placeholder - will be implemented with audit chain
_audit_entries: List[AuditEntry] = []


@router.get("/audit/log", response_model=List[AuditEntry])
async def get_audit_log(
    shipment_id: Optional[str] = None,
    limit: int = 50
):
    """Get audit trail entries."""
    entries = _audit_entries
    
    if shipment_id:
        entries = [e for e in entries if e.shipment_id == shipment_id]
    
    return entries[-limit:]


@router.get("/audit/verify", response_model=AuditVerification)
async def verify_audit_chain():
    """Verify audit chain integrity."""
    # Placeholder - will be implemented with audit chain verification
    return {
        "valid": True,
        "entries_checked": len(_audit_entries),
        "broken_at": None,
        "reason": None
    }