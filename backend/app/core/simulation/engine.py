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
    # Cargo thermostat setpoint (°C): midpoint of the shipment's safe
    # band. A working compressor cycles around it instead of running at
    # full capacity, so healthy telemetry holds the band instead of
    # drifting toward the model's unbounded full-cooling equilibrium.
    setpoint_temp: Optional[float] = None
    # Plan B diversion anchor (Patch #7): set by divert_to() when the
    # route is spliced onto a new target. Keeps route_progress continuous
    # across the diversion instead of snapping back to the time-only
    # interpolation of the original journey.
    diversion: Optional[dict] = None
    # Distance-calibration anchor: planned-corridor length (km), captured
    # when the start geometry is resolved. Route progress advances by real
    # distance per tick, so diverted/resumed legs travel at the same km/h
    # as the main corridor instead of crawling through a short leg at
    # fraction-per-tick pace.
    reference_total_km: float = 0.0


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
        self.speed_multiplier = 1.0
        
        # Active simulations
        self.simulations: Dict[str, SimulationState] = {}
        
        # Active scenarios
        self.active_scenarios: Dict[str, List[ActiveScenario]] = {}
        
        # Running flag
        self.running = False
        
        # Callbacks for telemetry updates
        self._telemetry_callbacks: List[Callable] = []

        # Callbacks for simulation lifecycle events (e.g. arrival auto-stop)
        self._simulation_event_callbacks: List[Callable] = []
        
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

    def add_simulation_event_callback(self, callback: Callable):
        """Register a callback for simulation lifecycle events."""
        self._simulation_event_callbacks.append(callback)
    
    def start_simulation(
        self,
        shipment: Shipment,
        initial_temp: float = 4.0,
        ambient_temp: float = 32.0,
        initial_sequence_number: int = 0,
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
        # Idempotent start: double-clicking Start, or a page refresh that
        # re-issues Start while the simulation is live, must not rewind the
        # truck to the origin. The running state (route progress, location,
        # temperature, sequence, active scenarios) is preserved as-is; a
        # genuinely fresh run still requires a prior stop (or no run).
        existing = self.simulations.get(shipment.shipment_id)
        if existing is not None:
            return existing

        # Create route from shipment
        route = shipment.route if shipment.route else [shipment.origin, shipment.destination]
        self.routes[shipment.shipment_id] = route
        # Piecewise-linear polyline through every waypoint; upgraded to road
        # geometry by prime_route_geometry() on the first tick.
        self._polylines[shipment.shipment_id] = self._build_polyline(
            [(point.lat, point.lon) for point in route]
        )
        reference_total_km = self._polylines[shipment.shipment_id]["total_km"]
        self._primed_ids.discard(shipment.shipment_id)
        
        # Initialize simulation state
        spec = shipment.holdover_spec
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
            sequence_number=initial_sequence_number,
            location=shipment.origin,
            setpoint_temp=(spec.min_temp + spec.max_temp) / 2.0,
            reference_total_km=reference_total_km,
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
        if self.active_scenarios.get(state.shipment_id):
            now = datetime.utcnow()
            for scenario in self.active_scenarios[state.shipment_id]:
                scenario_end = scenario.start_time + timedelta(seconds=scenario.duration)
                if now >= scenario_end and not scenario.completed:
                    scenario.completed = True

            # Rebuild the combined state from defaults and every scenario
            # that is still active. Resetting an expired scenario directly
            # can otherwise clear effects owned by overlapping scenarios.
            self._reset_scenario_effects(state, {})
            for scenario in self.active_scenarios[state.shipment_id]:
                if not scenario.completed:
                    self._apply_scenario_effects(state, scenario)
        
        # Update temperature using thermal model (thermostat-cycled around
        # the cargo setpoint so a working compressor holds the safe band)
        new_temp = self.thermal_model.calculate_temperature_step(
            current_temp=state.current_temp,
            ambient_temp=state.ambient_temp,
            compressor_state=state.compressor_state,
            door_state=state.door_state,
            time_step=self.update_interval,
            setpoint_temp=state.setpoint_temp,
        )
        state.current_temp = new_temp
        
        # Update humidity (correlated with temperature)
        state.current_humidity = self._calculate_humidity(
            state.current_temp,
            state.door_state
        )
        
        # Update route progress incrementally so changing the demo speed
        # multiplier accelerates smoothly without jumping the truck position.
        # Distance-calibrated: each tick advances the truck by the same real
        # distance it covers on the planned corridor, so diverted and resumed
        # legs travel at the same km/h as the main route instead of crawling
        # through a short leg at fraction-per-tick pace. On an unmodified
        # route (reference == active total) this reduces to the original
        # fraction-per-tick step exactly.
        polyline = self._polylines.get(state.shipment_id) or {}
        total_km = float(polyline.get("total_km") or 0.0)
        reference_km = float(state.reference_total_km or 0.0)
        if total_km > 0 and reference_km > 0:
            distance_step_km = (
                reference_km * (self.update_interval * self.speed_multiplier) / 36000.0
            )
            progress_step = distance_step_km / total_km
        else:
            progress_step = (self.update_interval * self.speed_multiplier) / 36000.0
        state.route_progress = min(1.0, state.route_progress + progress_step)
        
        # Update location based on route progress
        state.location = self._interpolate_location(state.shipment_id, state.route_progress)
    
    def _reset_scenario_effects(self, state: SimulationState, scenario: ActiveScenario):
        """Reset scenario effects when scenario ends."""
        effects = scenario.effects if isinstance(scenario, ActiveScenario) else scenario
        if not effects:
            effects = {
                "compressor_status": "working",
                "door_state": "closed",
                "ambient_temp": 32.0,
                "tamper": False,
                "signal_loss": False,
            }
        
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

        points = self._points_from_geojson(
            (result.get("data") or {}).get("coordinates")
        )
        if len(points) >= 2:
            self._polylines[shipment_id] = self._build_polyline(points)
            # The road geometry is what the truck actually runs on: keep the
            # distance-calibration anchor in step. Pre-splice only — after a
            # diversion the reference stays the planned-corridor length so
            # every leg plays at the same real-world pace.
            state = self.simulations.get(shipment_id)
            if state is not None:
                state.reference_total_km = self._polylines[shipment_id]["total_km"]

    @staticmethod
    def _points_from_geojson(coordinates) -> List[Tuple[float, float]]:
        """Parse GeoJSON ``[lon, lat]`` pairs into ``(lat, lon)`` points.

        Malformed pairs are skipped and consecutive duplicates dropped.
        """
        points: List[Tuple[float, float]] = []
        for pair in coordinates or []:
            if not isinstance(pair, (list, tuple)) or len(pair) < 2:
                continue
            try:
                lon, lat = float(pair[0]), float(pair[1])
            except (TypeError, ValueError):
                continue
            if not points or points[-1] != (lat, lon):
                points.append((lat, lon))
        return points

    async def divert_to(
        self,
        shipment_id: str,
        target_lat: float,
        target_lon: float,
        target_name: Optional[str] = None,
        route_override: Optional[Dict] = None,
    ) -> Optional[Dict]:
        """Splice a diversion leg onto the live polyline (Plan B, Patch #7).

        Resolves road geometry from the truck's current position to the
        target through the shared cached routing client (straight-line
        fallback when OSRM is unreachable), replaces the active polyline
        with *travelled prefix + diversion leg*, and remaps
        ``route_progress`` so the truck neither jumps nor rewinds: the
        anchor keeps its exact position and the remaining journey plays
        out at the same wall-clock rate toward the new target.

        Marks the simulation's geometry as primed so the run loop's
        per-start OSRM upgrade cannot clobber the diverted polyline.

        Args:
            shipment_id: Active simulation to divert.
            target_lat/target_lon: Diversion target coordinates.
            target_name: Optional display name for the target.
            route_override: Optional pre-resolved routing result (same
                shape ``RoutingClient.calculate_route`` returns) used
                instead of fetching the primary road — e.g. a specific
                OSRM alternative for ``alternative_route`` reroutes.

        Returns:
            ``None`` when the simulation is unknown; otherwise a dict with
            ``from_location``, ``target``, ``coordinates`` (GeoJSON
            ``[lon, lat]`` of the full diverted polyline), ``distance_km``,
            ``duration_min`` and ``provenance``.
        """
        state = self.simulations.get(shipment_id)
        if state is None:
            return None

        # Active polyline (rebuild from waypoints if it went missing).
        polyline = self._polylines.get(shipment_id)
        route = self.routes.get(shipment_id) or []
        prior_original = (
            (state.diversion or {}).get("original_destination")
            if isinstance(state.diversion, dict)
            else None
        )
        if prior_original:
            original_destination = Location(**prior_original)
        else:
            original_destination = route[-1] if route else None
        if (
            not polyline
            or len(polyline["points"]) < 2
            or polyline["total_km"] <= 0
        ):
            polyline = self._build_polyline([(point.lat, point.lon) for point in route])
            self._polylines[shipment_id] = polyline

        # GPS is authoritative for the splice anchor; route_progress may be
        # stale after a previous route edit or delayed telemetry update.
        if state.location is None:
            truck_lat, truck_lon = self._point_along(polyline, state.route_progress)
        else:
            truck_lat, truck_lon = state.location.lat, state.location.lon
        truck_location = Location(lat=truck_lat, lon=truck_lon)
        target_location = Location(
            lat=target_lat, lon=target_lon, name=target_name
        )

        # Diversion-leg geometry: prefer a caller-resolved override (a
        # specific OSRM alternative), else the primary road via OSRM (the
        # client also serves straight-line geometry with source="fallback"
        # offline); synthesize a two-point leg only when nothing comes back.
        result = route_override
        if result is None and self._routing_client is not None:
            try:
                result = await self._routing_client.calculate_route(
                    truck_location, target_location
                )
            except Exception:
                result = None
        data = (result or {}).get("data") or {}
        leg_points = self._points_from_geojson(data.get("coordinates"))
        provenance = {
            "source": (result or {}).get("source") or "fallback",
            "fetched_at": (result or {}).get("fetched_at"),
            "is_stale": bool((result or {}).get("is_stale", True)),
        }
        if not leg_points:
            leg_points = [(truck_lat, truck_lon), (target_lat, target_lon)]
            provenance = {
                "source": "fallback",
                "fetched_at": None,
                "is_stale": True,
                "error": "No routing geometry; straight-line leg used",
            }

        # Splice: travelled prefix (up to the enclosing segment) + the
        # interpolated truck point + the leg, terminating at the target.
        cumulative = polyline["cumulative"]
        truck_km = 0.0
        segment = 0
        nearest_distance = float("inf")
        for index, (start, end) in enumerate(zip(polyline["points"], polyline["points"][1:])):
            lat1, lon1 = start
            lat2, lon2 = end
            denominator = (lat2 - lat1) ** 2 + (lon2 - lon1) ** 2
            fraction = 0.0 if denominator == 0 else max(0.0, min(1.0, ((truck_lat - lat1) * (lat2 - lat1) + (truck_lon - lon1) * (lon2 - lon1)) / denominator))
            projected_lat = lat1 + fraction * (lat2 - lat1)
            projected_lon = lon1 + fraction * (lon2 - lon1)
            distance = haversine_km(
                truck_location, Location(lat=projected_lat, lon=projected_lon)
            )
            if distance < nearest_distance:
                nearest_distance = distance
                segment = index
                truck_km = cumulative[index] + fraction * (
                    cumulative[index + 1] - cumulative[index]
                )
        merged = polyline["points"][: segment + 1] + [(truck_lat, truck_lon)]
        # If leg_points is a full origin->destination alternative polyline
        # (starting far behind the mid-route truck), slice off its prefix up
        # to the point nearest the truck so the truck never drives backwards
        # to the origin before joining the selected highway.
        if len(leg_points) > 2:
            start_dist_km = haversine_km(
                truck_location, Location(lat=leg_points[0][0], lon=leg_points[0][1])
            )
            if start_dist_km > 5.0:
                nearest_idx = min(
                    range(len(leg_points)),
                    key=lambda idx: haversine_km(
                        truck_location,
                        Location(lat=leg_points[idx][0], lon=leg_points[idx][1]),
                    ),
                )
                join_lat, join_lon = leg_points[nearest_idx]
                join_dist_km = haversine_km(
                    truck_location, Location(lat=join_lat, lon=join_lon)
                )
                connector: List[Tuple[float, float]] = []
                if join_dist_km > 2.0 and self._routing_client is not None:
                    try:
                        conn_res = await self._routing_client.calculate_route(
                            truck_location, Location(lat=join_lat, lon=join_lon)
                        )
                        conn_coords = ((conn_res or {}).get("data") or {}).get("coordinates")
                        connector = self._points_from_geojson(conn_coords)
                    except Exception:
                        connector = []
                leg_points = connector + leg_points[nearest_idx:]
        for point in leg_points:
            if merged and merged[-1] == point:
                continue
            merged.append(point)
        if merged[-1] != (target_lat, target_lon):
            merged.append((target_lat, target_lon))

        new_polyline = self._build_polyline(merged)
        if new_polyline["total_km"] <= 0:
            return None
        self._polylines[shipment_id] = new_polyline
        # The diverted route now ends at the target; keep the waypoint list
        # truthful for any later polyline rebuild. A fresh simulation start
        # replaces it from the shipment record.
        route.append(target_location)
        # Geometry is resolved for this start — block prime_route_geometry()
        # from overwriting the spliced polyline on the next tick.
        self._primed_ids.add(shipment_id)

        # Distance/duration: prefer the routing result, else geometry,
        # else a great-circle estimate at the fallback speed.
        distance_km = None
        if data.get("distance_m") is not None:
            try:
                distance_km = round(float(data["distance_m"]) / 1000.0, 1)
            except (TypeError, ValueError):
                distance_km = None
        if distance_km is None:
            leg_total = self._build_polyline(leg_points)["total_km"]
            distance_km = round(
                leg_total if leg_total > 0
                else haversine_km(truck_location, target_location),
                1,
            )
        duration_min = None
        if data.get("duration_s") is not None:
            try:
                duration_min = round(float(data["duration_s"]) / 60.0, 1)
            except (TypeError, ValueError):
                duration_min = None
        if duration_min is None:
            duration_min = round(distance_km, 1)  # ~60 km/h fallback estimate

        # Progress remap: the anchor sits at truck_km along the new
        # polyline (the prefix geometry is identical), so the truck holds
        # its position and crawls toward the target from here.
        state.diversion = {
            "progress": truck_km / new_polyline["total_km"],
            "elapsed_time": state.elapsed_time,
            "target_name": target_name,
            "target_coords": {"lat": target_lat, "lon": target_lon},
            "original_destination": (
                original_destination.model_dump(mode="json")
                if original_destination
                and haversine_km(original_destination, target_location) > 0.1
                else None
            ),
            "diverted_at": datetime.utcnow().isoformat(),
        }
        # The tick loop interpolates with route_progress. Remap it to the
        # splice point now or the next tick will use the old route fraction.
        state.route_progress = state.diversion["progress"]
        state.location = Location(
            lat=round(truck_lat, 4), lon=round(truck_lon, 4), name=None
        )

        return {
            "from_location": {
                "lat": round(truck_lat, 4),
                "lon": round(truck_lon, 4),
            },
            "target": {
                "lat": target_lat,
                "lon": target_lon,
                "name": target_name,
            },
            "coordinates": [
                [lon, lat] for (lat, lon) in new_polyline["points"]
            ],
            "distance_km": distance_km,
            "duration_min": duration_min,
            "route_progress": state.route_progress,
            "provenance": provenance,
        }

    async def resume_from_diverted_depot(self, shipment_id: str) -> Optional[Dict]:
        """Continue from the depot to the shipment's original destination."""
        state = self.simulations.get(shipment_id)
        diversion = state.diversion if state else None
        destination_data = diversion.get("original_destination") if diversion else None
        if state is None or not destination_data or state.location is None:
            return None

        destination = Location.model_validate(destination_data)
        origin = Location(
            lat=state.location.lat,
            lon=state.location.lon,
            name=diversion.get("target_name"),
        )
        result = None
        if self._routing_client is not None:
            try:
                result = await self._routing_client.calculate_route(origin, destination)
            except Exception:
                result = None
        points = self._points_from_geojson(
            (result or {}).get("data", {}).get("coordinates")
        )
        if len(points) < 2:
            points = [(origin.lat, origin.lon), (destination.lat, destination.lon)]

        self.routes[shipment_id] = [origin, destination]
        self._polylines[shipment_id] = self._build_polyline(points)
        self._primed_ids.add(shipment_id)
        state.route_progress = 0.0
        state.location = origin
        state.diversion = None
        return {
            "event": "depot_reached",
            "shipment_id": shipment_id,
            "depot_name": diversion.get("target_name") or "Cold depot",
            "destination": destination.name or "original destination",
            "coordinates": [[lon, lat] for lat, lon in points],
            "timestamp": datetime.utcnow().isoformat(),
        }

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
            compressor_status={
                CompressorState.WORKING: CompressorStatus.WORKING,
                CompressorState.DEGRADED: CompressorStatus.DEGRADED,
                CompressorState.FAILED: CompressorStatus.FAILED,
                CompressorState.OFF: CompressorStatus.OFF,
            }[state.compressor_state],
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

                # Sensor readings are intentionally withheld during signal
                # loss, but the simulated vehicle still moves. Keep the map
                # and journey progress tied to the server-side route state so
                # the dashboard does not make the truck appear stalled.
                if state.signal_loss:
                    event = {
                        "event": "truck_progress",
                        "shipment_id": shipment_id,
                        "route_progress": state.route_progress,
                        "location": state.location.model_dump(mode="json") if state.location else None,
                        "door_state": state.door_state.value,
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                    for callback in self._simulation_event_callbacks:
                        try:
                            if asyncio.iscoroutinefunction(callback):
                                await callback(event)
                            else:
                                callback(event)
                        except Exception as exc:
                            print(f"Error in simulation progress callback: {exc}")
                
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

                # A cold-depot diversion is a checkpoint, then the shipment
                # continues from there to its original destination.
                if state.route_progress >= 1.0 and state.diversion and state.diversion.get("original_destination"):
                    # Hold at the depot until the operator acknowledges the
                    # checkpoint popup. The frontend resumes via the existing
                    # restore_original reroute action after Continue journey.
                    if not state.diversion.get("depot_reached"):
                        state.diversion["depot_reached"] = True
                        event = {
                            "event": "depot_reached",
                            "shipment_id": shipment_id,
                            "depot_name": state.diversion.get("target_name") or "Cold depot",
                            "destination": state.diversion["original_destination"].get("name") or "original destination",
                            "timestamp": datetime.utcnow().isoformat(),
                        }
                        for callback in self._simulation_event_callbacks:
                            try:
                                if asyncio.iscoroutinefunction(callback):
                                    await callback(event)
                                else:
                                    callback(event)
                            except Exception as exc:
                                print(f"Error in simulation event callback: {exc}")
                    continue

                # Auto-stop at arrival (audit #18): a simulation that has
                # reached the destination must not keep emitting 100%
                # telemetry forever — a zombie loop like that keeps writing
                # "arrived" readings into the store, keeps Stop as the only
                # escape in the UI, and makes every later page load render a
                # completed journey. The final reading was just dispatched;
                # retire the simulation and announce it so connected clients
                # can fall back to Start.
                if state.route_progress >= 1.0:
                    self.stop_simulation(shipment_id)
                    event = {
                        "event": "simulation_stopped",
                        "shipment_id": shipment_id,
                        "reason": "arrival",
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                    for callback in self._simulation_event_callbacks:
                        try:
                            if asyncio.iscoroutinefunction(callback):
                                await callback(event)
                            else:
                                callback(event)
                        except Exception as exc:
                            print(f"Error in simulation event callback: {exc}")

            await asyncio.sleep(self.update_interval)
    
    def stop(self):
        """Stop the simulation loop."""
        self.running = False
