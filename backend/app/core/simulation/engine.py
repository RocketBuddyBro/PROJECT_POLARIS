"""
Simulation engine for POLARIS cold-chain platform.

Manages active shipment simulations, generates telemetry, and applies
disruption scenarios.
"""

import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Callable, Tuple
from dataclasses import dataclass, field

from app.core.external.routing import RoutingClient, haversine_km
from app.core.simulation.thermal import (
    ThermalModel,
    ThermalParameters,
    CompressorState,
    DoorState,
)
from app.models.shipment import Shipment, Location
from app.models.sensor import SensorReading, CompressorStatus, DoorState as SensorDoorState


@dataclass
class SimulationState:
    """State of a single shipment simulation."""
    shipment_id: str
    current_temp: float
    current_humidity: float
    compressor_state: CompressorState
    door_state: DoorState
    ambient_temp: float
    route_progress: float  # 0.0 to 1.0
    start_time: datetime
    elapsed_time: float
    sequence_number: int = 0
    location: Optional[Location] = None
    tamper_active: bool = False
    signal_loss: bool = False


@dataclass
class ActiveScenario:
    """An active scenario being applied to a simulation."""
    scenario_id: str
    shipment_id: str
    start_time: datetime
    duration: float
    effects: dict
    completed: bool = False


class SimulationEngine:
    """
    Main simulation engine for POLARIS.
    
    Manages multiple shipment simulations, generates realistic telemetry,
    and applies disruption scenarios.
    """
    
    def __init__(
        self,
        thermal_model: Optional[ThermalModel] = None,
        update_interval: float = 2.0,
        time_step: float = 1.0,
        routing_client: Optional[RoutingClient] = None
    ):
        """
        Initialize simulation engine.
        
        Args:
            thermal_model: Thermal physics model. If None, creates default.
            update_interval: Interval between updates (seconds)
            time_step: Physics time step (seconds)
            routing_client: Shared cached RoutingClient used to resolve road
                geometry once per simulation start. Optional: without it (or
                when OSRM is unreachable) the engine interpolates piecewise
                linearly through every route waypoint.
        """
        self.thermal_model = thermal_model or ThermalModel()
        self.update_interval = update_interval
        self.time_step = time_step
        
        # Active simulations
        self.simulations: Dict[str, SimulationState] = {}
        
        # Active scenarios
        self.active_scenarios: Dict[str, List[ActiveScenario]] = {}
        
        # Running flag
        self.running = False
        
        # Callbacks for telemetry updates
        self._telemetry_callbacks: List[Callable] = []
        
        # Route waypoints per shipment (fallback polyline source)
        self.routes: Dict[str, List[Location]] = {}
        
        # Active interpolation polyline per shipment: {"points": [(lat, lon)],
        # "cumulative": [km], "total_km": float}. Built from route waypoints at
        # start, upgraded to OSRM road geometry on the first tick.
        self._polylines: Dict[str, Dict] = {}
        
        # Shared cached routing client + per-start resolution guard.
        self._routing_client = routing_client
        self._primed_ids: set = set()
    
    def add_telemetry_callback(self, callback: Callable):
        """Register a callback for telemetry updates."""
        self._telemetry_callbacks.append(callback)
    
    def start_simulation(
        self,
        shipment: Shipment,
        initial_temp: float = 4.0,
        ambient_temp: float = 32.0
    ) -> SimulationState:
        """
        Start a new shipment simulation.
        
        Args:
            shipment: Shipment to simulate
            initial_temp: Initial internal temperature (°C)
            ambient_temp: Initial ambient temperature (°C)
            
        Returns:
            Initial simulation state
        """
        # Create route from shipment
        route = shipment.route if shipment.route else [shipment.origin, shipment.destination]
        self.routes[shipment.shipment_id] = route
        # Piecewise-linear polyline through every waypoint; upgraded to road
        # geometry by prime_route_geometry() on the first tick.
        self._polylines[shipment.shipment_id] = self._build_polyline(
            [(point.lat, point.lon) for point in route]
        )
        self._primed_ids.discard(shipment.shipment_id)
        
        # Initialize simulation state
        state = SimulationState(
            shipment_id=shipment.shipment_id,
            current_temp=initial_temp,
            current_humidity=65.0,
            compressor_state=CompressorState.WORKING,
            door_state=DoorState.CLOSED,
            ambient_temp=ambient_temp,
            route_progress=0.0,
            start_time=datetime.utcnow(),
            elapsed_time=0.0,
            sequence_number=0,
            location=shipment.origin
        )
        
        self.simulations[shipment.shipment_id] = state
        self.active_scenarios[shipment.shipment_id] = []
        
        return state
    
    def stop_simulation(self, shipment_id: str):
        """Stop a shipment simulation."""
        if shipment_id in self.simulations:
            del self.simulations[shipment_id]
        if shipment_id in self.active_scenarios:
            del self.active_scenarios[shipment_id]
        self._polylines.pop(shipment_id, None)
        self._primed_ids.discard(shipment_id)
    
    def get_simulation(self, shipment_id: str) -> Optional[SimulationState]:
        """Get simulation state for a shipment."""
        return self.simulations.get(shipment_id)

    def fast_forward_simulation(self, shipment_id: str) -> Optional[SimulationState]:
        """Move an active demo simulation to its route destination."""
        state = self.simulations.get(shipment_id)
        if state is None:
            return None

        state.elapsed_time = max(state.elapsed_time, 36000)
        state.route_progress = 1.0
        state.location = self._interpolate_location(shipment_id, state.route_progress)
        return state
    
    def list_simulations(self) -> List[str]:
        """List all active simulation IDs."""
        return list(self.simulations.keys())
    
    def apply_scenario(
        self,
        shipment_id: str,
        scenario_id: str,
        duration: float,
        effects: dict
    ) -> ActiveScenario:
        """
        Apply a disruption scenario to a shipment.
        
        Args:
            shipment_id: Target shipment
            scenario_id: Scenario identifier
            duration: Scenario duration (seconds)
            effects: Scenario effects
            
        Returns:
            Active scenario object
        """
        if shipment_id not in self.simulations:
            raise ValueError(f"Simulation not found: {shipment_id}")
        
        scenario = ActiveScenario(
            scenario_id=scenario_id,
            shipment_id=shipment_id,
            start_time=datetime.utcnow(),
            duration=duration,
            effects=effects
        )
        
        if shipment_id not in self.active_scenarios:
            self.active_scenarios[shipment_id] = []
        
        self.active_scenarios[shipment_id].append(scenario)
        
        return scenario
    
    def _apply_scenario_effects(self, state: SimulationState, scenario: ActiveScenario):
        """Apply scenario effects to simulation state."""
        effects = scenario.effects
        
        # Compressor state
        if "compressor_status" in effects:
            status_map = {
                "working": CompressorState.WORKING,
                "degraded": CompressorState.DEGRADED,
                "failed": CompressorState.FAILED,
                "off": CompressorState.OFF
            }
            state.compressor_state = status_map.get(
                effects["compressor_status"], 
                CompressorState.WORKING
            )
        
        # Door state
        if "door_state" in effects:
            state.door_state = DoorState.OPEN if effects["door_state"] == "open" else DoorState.CLOSED
        
        # Ambient temperature
        if "ambient_temp" in effects:
            state.ambient_temp = effects["ambient_temp"]
        
        if "tamper" in effects:
            state.tamper_active = bool(effects["tamper"])

        if "signal_loss" in effects:
            state.signal_loss = bool(effects["signal_loss"])
    
    def _update_simulation(self, state: SimulationState):
        """Update a single simulation state."""
        # Update elapsed time
        state.elapsed_time += self.update_interval
        state.sequence_number += 1
        
        # Apply active scenarios
        if state.shipment_id in self.active_scenarios:
            now = datetime.utcnow()
            for scenario in self.active_scenarios[state.shipment_id]:
                # Check if scenario is still active
                scenario_end = scenario.start_time + timedelta(seconds=scenario.duration)
                
                if now < scenario_end and not scenario.completed:
                    self._apply_scenario_effects(state, scenario)
                elif now >= scenario_end and not scenario.completed:
                    scenario.completed = True
                    # Reset effects when scenario ends
                    self._reset_scenario_effects(state, scenario)
        
        # Update temperature using thermal model
        new_temp = self.thermal_model.calculate_temperature_step(
            current_temp=state.current_temp,
            ambient_temp=state.ambient_temp,
            compressor_state=state.compressor_state,
            door_state=state.door_state,
            time_step=self.update_interval
        )
        state.current_temp = new_temp
        
        # Update humidity (correlated with temperature)
        state.current_humidity = self._calculate_humidity(
            state.current_temp,
            state.door_state
        )
        
        # Update route progress (simplified - linear interpolation)
        # In a real implementation, this would use actual route distance and speed
        state.route_progress = min(1.0, state.elapsed_time / 36000)  # Assume 10-hour journey
        
        # Update location based on route progress
        state.location = self._interpolate_location(state.shipment_id, state.route_progress)
    
    def _reset_scenario_effects(self, state: SimulationState, scenario: ActiveScenario):
        """Reset scenario effects when scenario ends."""
        effects = scenario.effects
        
        # Reset compressor to working
        if "compressor_status" in effects:
            state.compressor_state = CompressorState.WORKING
        
        # Reset door to closed
        if "door_state" in effects:
            state.door_state = DoorState.CLOSED
        
        # Reset ambient temperature (would fetch from weather API in real implementation)
        if "ambient_temp" in effects:
            state.ambient_temp = 32.0  # Default ambient

        if "tamper" in effects:
            state.tamper_active = False

        if "signal_loss" in effects:
            state.signal_loss = False
    
    def _calculate_humidity(self, temperature: float, door_state: DoorState) -> float:
        """Calculate humidity based on temperature and door state."""
        # Base humidity
        humidity = 65.0
        
        # Temperature correlation
        humidity += (temperature - 4.0) * 0.5
        
        # Door open spike
        if door_state == DoorState.OPEN:
            humidity += 15.0
        
        # Add noise
        import random
        humidity += random.gauss(0, 2.0)
        
        # Clamp to 0-100
        return max(0.0, min(100.0, round(humidity, 1)))
    
    @staticmethod
    def _build_polyline(points: List[Tuple[float, float]]) -> Dict:
        """Cumulative-distance index over (lat, lon) points."""
        cumulative = [0.0]
        for (lat1, lon1), (lat2, lon2) in zip(points, points[1:]):
            cumulative.append(
                cumulative[-1]
                + haversine_km(
                    Location(lat=lat1, lon=lon1),
                    Location(lat=lat2, lon=lon2),
                )
            )
        return {
            "points": list(points),
            "cumulative": cumulative,
            "total_km": cumulative[-1],
        }

    @staticmethod
    def _point_along(polyline: Dict, progress: float) -> Tuple[float, float]:
        """Position at `progress` (0..1) of the polyline's total length."""
        points = polyline["points"]
        cumulative = polyline["cumulative"]
        target = min(max(progress, 0.0), 1.0) * polyline["total_km"]
        for index in range(len(points) - 1):
            segment_start = cumulative[index]
            segment_end = cumulative[index + 1]
            if target <= segment_end or index == len(points) - 2:
                span = segment_end - segment_start
                fraction = 0.0 if span <= 0 else (target - segment_start) / span
                (lat1, lon1), (lat2, lon2) = points[index], points[index + 1]
                return (
                    lat1 + (lat2 - lat1) * fraction,
                    lon1 + (lon2 - lon1) * fraction,
                )
        return points[-1]

    async def prime_route_geometry(self, shipment_id: str) -> None:
        """Resolve road geometry once per simulation start (idempotent).

        Uses the shared cached ``RoutingClient`` (one call per start; the
        client's TTL cache protects the network). Any failure — OSRM
        offline, ``source="fallback"``, malformed coordinates — leaves the
        piecewise-linear waypoint polyline in place, so the truck always
        moves.
        """
        if self._routing_client is None or shipment_id in self._primed_ids:
            return
        self._primed_ids.add(shipment_id)

        route = self.routes.get(shipment_id) or []
        if len(route) < 2:
            return
        origin, destination = route[0], route[-1]
        try:
            result = await self._routing_client.calculate_route(origin, destination)
        except Exception:
            return
        if not result or result.get("source") == "fallback":
            return

        coordinates = (result.get("data") or {}).get("coordinates") or []
        points: List[Tuple[float, float]] = []
        for pair in coordinates:
            if not isinstance(pair, (list, tuple)) or len(pair) < 2:
                continue
            try:
                lon, lat = float(pair[0]), float(pair[1])
            except (TypeError, ValueError):
                continue
            if not points or points[-1] != (lat, lon):
                points.append((lat, lon))
        if len(points) >= 2:
            self._polylines[shipment_id] = self._build_polyline(points)

    def _interpolate_location(self, shipment_id: str, progress: float) -> Location:
        """Interpolate the truck position along the active polyline.

        Prefers OSRM road geometry resolved at simulation start; falls back
        to piecewise-linear interpolation through every route waypoint
        (including intermediate checkpoints such as Indore).
        """
        route = self.routes.get(shipment_id, [])
        if len(route) < 2:
            # Fallback to origin
            return route[0] if route else Location(lat=13.0827, lon=80.2707, name="Unknown")

        polyline = self._polylines.get(shipment_id)
        if (
            not polyline
            or len(polyline["points"]) < 2
            or polyline["total_km"] <= 0
        ):
            polyline = self._build_polyline([(point.lat, point.lon) for point in route])
            self._polylines[shipment_id] = polyline

        lat, lon = self._point_along(polyline, progress)
        return Location(lat=round(lat, 4), lon=round(lon, 4), name=None)
    
    def generate_telemetry(self, state: SimulationState, tampered: bool = False) -> SensorReading:
        """
        Generate a sensor reading from simulation state.
        
        Args:
            state: Current simulation state
            tampered: If True, generate tampered readings
            
        Returns:
            Sensor reading
        """
        # Get true temperature from physics model
        true_temp = state.current_temp
        
        # If tampered, use fake "normal" temperature
        if tampered or state.tamper_active:
            reported_temp = 4.0  # Always shows "safe"
            reported_humidity = 65.0
        else:
            # Add realistic sensor noise
            reported_temp = self.thermal_model.add_sensor_noise(true_temp)
            reported_humidity = state.current_humidity
        
        # Create reading
        reading_id = f"read-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"
        
        reading = SensorReading(
            reading_id=reading_id,
            shipment_id=state.shipment_id,
            timestamp=datetime.utcnow(),
            temperature=round(reported_temp, 2),
            humidity=reported_humidity,
            door_state=SensorDoorState.OPEN if state.door_state == DoorState.OPEN else SensorDoorState.CLOSED,
            compressor_status=CompressorStatus.WORKING if state.compressor_state == CompressorState.WORKING else (
                CompressorStatus.DEGRADED if state.compressor_state == CompressorState.DEGRADED else CompressorStatus.FAILED
            ),
            location=state.location or Location(lat=0, lon=0),
            sequence_number=state.sequence_number,
            trust_score=20 if tampered or state.tamper_active else 100,
            route_progress=state.route_progress,
        )
        
        return reading
    
    async def run(self):
        """Run the simulation loop."""
        self.running = True
        
        while self.running:
            # Resolve road geometry once per newly started simulation
            # (idempotent; no-op once primed or without a routing client).
            for shipment_id in list(self.simulations.keys()):
                await self.prime_route_geometry(shipment_id)

            for shipment_id, state in list(self.simulations.items()):
                # Update simulation
                self._update_simulation(state)
                
                # Generate telemetry
                reading = self.generate_telemetry(state)
                
                # Notify callbacks
                for callback in self._telemetry_callbacks:
                    try:
                        if asyncio.iscoroutinefunction(callback):
                            await callback(reading)
                        else:
                            callback(reading)
                    except Exception as e:
                        # Log error but continue
                        print(f"Error in telemetry callback: {e}")
            
            await asyncio.sleep(self.update_interval)
    
    def stop(self):
        """Stop the simulation loop."""
        self.running = False