"""Shipment API routes."""

from typing import List
from fastapi import APIRouter, HTTPException, Request

from app.models.shipment import Shipment, ShipmentCreate, ShipmentStatus

router = APIRouter()


@router.get("/shipments", response_model=List[Shipment])
async def list_shipments(request: Request):
    """List all active shipments."""
    return request.app.state.runtime.list_shipments()


@router.get("/shipments/{shipment_id}", response_model=Shipment)
async def get_shipment(shipment_id: str, request: Request):
    """Get shipment details."""
    shipment = request.app.state.runtime.get_shipment(shipment_id)
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")
    return shipment


@router.post("/shipments", response_model=Shipment)
async def create_shipment(shipment: ShipmentCreate, request: Request):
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
    return request.app.state.runtime.create_shipment(shipment_obj)


@router.get("/shipments/{shipment_id}/history")
async def get_shipment_history(
    shipment_id: str,
    request: Request,
    limit: int = 100,
):
    """Get historical sensor readings for a shipment."""
    if not request.app.state.runtime.get_shipment(shipment_id):
        raise HTTPException(status_code=404, detail="Shipment not found")

    readings = request.app.state.runtime.list_readings(shipment_id, limit)
    return {
        "shipment_id": shipment_id,
        "readings": [reading.model_dump(mode="json") for reading in readings],
    }