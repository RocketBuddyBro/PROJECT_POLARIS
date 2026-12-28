"""API routes package."""

from app.api.routes import (
    alerts,
    audit,
    auth,
    demo,
    health,
    intelligence,
    shipments,
    simulation,
)

__all__ = [
    "shipments",
    "simulation",
    "alerts",
    "audit",
    "health",
    "intelligence",
    "auth",
    "demo",
]
