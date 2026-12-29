"""WebSocket handlers for real-time communication."""

import json
import asyncio
from typing import Dict, Set
from fastapi import WebSocket, WebSocketDisconnect

from app.models.sensor import SensorReading


class ConnectionManager:
    """Manages WebSocket connections."""
    
    def __init__(self):
        # Active connections by shipment_id
        self.shipment_connections: Dict[str, Set[WebSocket]] = {}
        # Alert connections
        self.alert_connections: Set[WebSocket] = set()
        # Simulation connections
        self.simulation_connections: Set[WebSocket] = set()
    
    async def connect_shipment(self, websocket: WebSocket, shipment_id: str):
        """Connect a WebSocket to a shipment stream."""
        await websocket.accept()
        
        if shipment_id not in self.shipment_connections:
            self.shipment_connections[shipment_id] = set()
        
        self.shipment_connections[shipment_id].add(websocket)
    
    async def connect_alerts(self, websocket: WebSocket):
        """Connect a WebSocket to alert stream."""
        await websocket.accept()
        self.alert_connections.add(websocket)
    
    async def connect_simulation(self, websocket: WebSocket):
        """Connect a WebSocket to simulation stream."""
        await websocket.accept()
        self.simulation_connections.add(websocket)
    
    def disconnect_shipment(self, websocket: WebSocket, shipment_id: str):
        """Disconnect a WebSocket from shipment stream."""
        if shipment_id in self.shipment_connections:
            self.shipment_connections[shipment_id].discard(websocket)
            if not self.shipment_connections[shipment_id]:
                del self.shipment_connections[shipment_id]
    
    def disconnect_alerts(self, websocket: WebSocket):
        """Disconnect a WebSocket from alert stream."""
        self.alert_connections.discard(websocket)
    
    def disconnect_simulation(self, websocket: WebSocket):
        """Disconnect a WebSocket from simulation stream."""
        self.simulation_connections.discard(websocket)
    
    async def broadcast_telemetry(self, shipment_id: str, reading: SensorReading):
        """Broadcast telemetry to all connections for a shipment."""
        if shipment_id not in self.shipment_connections:
            return
        
        message = {
            "type": "sensor_update",
            "data": reading.model_dump(mode="json"),
            "timestamp": reading.timestamp.isoformat()
        }
        
        disconnected = set()
        for connection in self.shipment_connections[shipment_id]:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.add(connection)
        
        # Clean up disconnected connections
        for connection in disconnected:
            self.disconnect_shipment(connection, shipment_id)
    
    async def broadcast_shipment_event(self, shipment_id: str, message: dict):
        """Send a lifecycle frame (e.g. simulation_stopped) to one shipment's clients."""
        connections = self.shipment_connections.get(shipment_id)
        if not connections:
            return

        disconnected = set()
        for connection in list(connections):
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.add(connection)

        for connection in disconnected:
            self.disconnect_shipment(connection, shipment_id)

    async def broadcast_alert(self, alert_data: dict):
        """Broadcast alert to all connections."""
        message = {
            "type": "new_alert",
            "data": alert_data,
            "timestamp": alert_data.get("timestamp")
        }
        
        disconnected = set()
        for connection in self.alert_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.add(connection)
        
        for connection in disconnected:
            self.disconnect_alerts(connection)
    
    async def broadcast_simulation_event(self, event_data: dict):
        """Broadcast simulation event to all connections."""
        message = {
            "type": "simulation_event",
            "data": event_data,
            "timestamp": event_data.get("timestamp")
        }
        
        disconnected = set()
        for connection in self.simulation_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.add(connection)
        
        for connection in disconnected:
            self.disconnect_simulation(connection)


# Global connection manager
manager = ConnectionManager()