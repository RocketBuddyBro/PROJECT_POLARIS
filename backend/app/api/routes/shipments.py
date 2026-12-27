"""Shipment API routes."""

from typing import List
from fastapi import APIRouter, HTTPException, Depends

from app.models.shipment import Shipment, ShipmentCreate, ShipmentStatus

router = APIRouter()

# In-memory storage for now (will be replaced with database)
_shipments: dict = {}


@router.get("/shipments", response_model=List[Shipment])
async def list_shipments():
    """List all active shipments."""
    return list(_shipments.values())


@router.get("/shipments/{shipment_id}", response_model=Shipment)
async def get_shipment(shipment_id: str):
    """Get shipment details."""
    if shipment_id not in _shipments:
        raise HTTPException(status_code=404, detail="Shipment not found")
    return _shipments[shipment_id]


@router.post("/shipments", response_model=Shipment)
async def create_shipment(shipment: ShipmentCreate):
    """Create a new shipment."""
    shipment_obj = Shipment(
        shipment_id=shipment.shipment_id,
        cargo_type=shipment.cargo_type,
        origin=shipment.origin,
        destination=shipment.destination,
        holdover_spec=shipment.holdover_spec,
        estimated_arrival=shipment.estimated_arrival,
        status=ShipmentStatus.PENDING
    )
    _shipments[shipment.shipment_id] = shipment_obj
    return shipment_obj


@router.get("/shipments/{shipment_id}/history")
async def get_shipment_history(shipment_id: str, limit: int = 100):
    """Get historical sensor readings for a shipment."""
    # Placeholder - will be implemented with database
    return {
        "shipment_id": shipment_id,
        "readings": [],
        "message": "History endpoint - implementation pending"
    }