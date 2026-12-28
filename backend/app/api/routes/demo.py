"""Demo operations routes (Phase 4).

``POST /api/demo/reset`` is a destructive, demo-mode-gated reset that
makes the hackathon demo repeatable: stop everything, wipe runtime
state, re-seed demo shipments, and open a fresh audit chain.
"""

from fastapi import APIRouter, Depends, HTTPException, Request

from app.config import settings
from app.core.auth.dependencies import require_role

router = APIRouter()


@router.post("/demo/reset")
async def reset_demo(
    request: Request,
    _user: dict = Depends(require_role("admin")),
):
    """Reset the demo to a pristine state.

    Requires ``DEMO_MODE=true`` (403 otherwise) and — when auth is
    enabled — the ``admin`` role. Stops all simulations, wipes
    readings/alerts/audit/offline-queue/shipments, re-seeds the demo
    shipments (base + extra files), and records a ``demo_reset`` audit
    entry as the first link of a fresh chain.
    """
    if not settings.demo_mode:
        raise HTTPException(
            status_code=403,
            detail="Demo reset requires DEMO_MODE=true",
        )
    runtime = request.app.state.runtime
    return runtime.reset_demo()
