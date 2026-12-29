"""
POLARIS - Space-Powered Intelligent Cold-Chain Resilience Platform

Main FastAPI application.
"""

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import shipments, simulation, alerts, audit, health, intelligence, auth, demo
from app.api.websocket import manager
from app.runtime import RuntimeState
from app.core.simulation.engine import SimulationEngine
from app.core.simulation.thermal import ThermalModel
from app.core.external.weather import WeatherClient
from app.core.external.space_weather import SpaceWeatherClient
from app.core.external.routing import RoutingClient
from app.db.storage import SQLiteStore


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    thermal_model = ThermalModel()
    # Created before the engine so simulation start can resolve road
    # geometry through the same cached client the reroute endpoints use.
    routing_client = RoutingClient()
    simulation_engine = SimulationEngine(
        thermal_model=thermal_model,
        update_interval=settings.simulation_update_interval,
        time_step=settings.simulation_tick_rate,
        routing_client=routing_client
    )
    runtime = RuntimeState(
        store=SQLiteStore(settings.database_url),
        engine=simulation_engine,
    )
    runtime.initialize()
    runtime.seed_demo_data()
    simulation_engine.add_telemetry_callback(runtime.handle_telemetry)
    simulation_engine.add_simulation_event_callback(runtime.handle_simulation_stopped)
    app.state.runtime = runtime

    # External feed clients (created lazily per request path; never block
    # startup — all fetches degrade gracefully with provenance metadata).
    weather_client = WeatherClient()
    space_weather_client = SpaceWeatherClient()
    app.state.weather_client = weather_client
    app.state.space_weather_client = space_weather_client
    app.state.routing_client = routing_client

    task = asyncio.create_task(simulation_engine.run())
    try:
        yield
    finally:
        simulation_engine.stop()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        await weather_client.aclose()
        await space_weather_client.aclose()
        await routing_client.aclose()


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
app.include_router(intelligence.router, prefix="/api", tags=["intelligence"])
app.include_router(auth.router, prefix="/api", tags=["auth"])
app.include_router(demo.router, prefix="/api", tags=["demo"])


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