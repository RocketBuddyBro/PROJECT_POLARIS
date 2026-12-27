"""
POLARIS - Space-Powered Intelligent Cold-Chain Resilience Platform

Main FastAPI application.
"""

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import shipments, simulation, alerts, audit, health
from app.api.websocket import manager
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import ThermalModel

# Global simulation engine
simulation_engine: SimulationEngine = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    global simulation_engine
    
    # Initialize simulation engine
    thermal_model = ThermalModel()
    simulation_engine = SimulationEngine(
        thermal_model=thermal_model,
        update_interval=settings.simulation_update_interval,
        time_step=settings.simulation_tick_rate
    )
    
    # Start simulation loop in background
    asyncio.create_task(simulation_engine.run())
    
    yield
    
    # Cleanup
    if simulation_engine:
        simulation_engine.stop()


# Create FastAPI app
app = FastAPI(
    title="POLARIS",
    description="Space-Powered Intelligent Cold-Chain Resilience Platform",
    version="0.1.0",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, restrict to specific origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, tags=["health"])
app.include_router(shipments.router, prefix="/api", tags=["shipments"])
app.include_router(simulation.router, prefix="/api", tags=["simulation"])
app.include_router(alerts.router, prefix="/api", tags=["alerts"])
app.include_router(audit.router, prefix="/api", tags=["audit"])


# WebSocket endpoints
@app.websocket("/ws/shipments/{shipment_id}")
async def websocket_shipment(websocket: WebSocket, shipment_id: str):
    """WebSocket endpoint for shipment telemetry stream."""
    await manager.connect_shipment(websocket, shipment_id)
    
    try:
        while True:
            # Receive messages (if any)
            data = await websocket.receive_text()
            # Handle client messages if needed
    except WebSocketDisconnect:
        manager.disconnect_shipment(websocket, shipment_id)


@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket):
    """WebSocket endpoint for alert stream."""
    await manager.connect_alerts(websocket)
    
    try:
        while True:
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect_alerts(websocket)


@app.websocket("/ws/simulation")
async def websocket_simulation(websocket: WebSocket):
    """WebSocket endpoint for simulation events."""
    await manager.connect_simulation(websocket)
    
    try:
        while True:
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect_simulation(websocket)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)