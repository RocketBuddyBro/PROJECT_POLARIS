"""
Thermal physics model for POLARIS cold-chain simulation.

Implements a simplified lumped thermal model:
    C_eff × dT/dt = UA(T_ambient - T) - Q_cooling + Q_door

Where:
    C_eff: Effective thermal capacity of container + cargo (J/K)
    UA: Overall heat transfer coefficient (W/K)
    T_ambient: External ambient temperature (°C)
    T: Internal temperature (°C)
    Q_cooling: Refrigeration cooling capacity (W)
    Q_door: Door-opening heat influx (W)

NOTE: Parameter values are based on typical refrigerated transport literature
and are approximations for simulation purposes. They are not authoritative
scientific measurements for specific container models.
"""

import math
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class CompressorState(Enum):
    """Refrigeration compressor states."""
    OFF = "off"
    WORKING = "working"
    DEGRADED = "degraded"
    FAILED = "failed"


class DoorState(Enum):
    """Door states."""
    CLOSED = "closed"
    OPEN = "open"


@dataclass
class ThermalParameters:
    """
    Thermal parameters for a refrigerated container.
    
    All units are SI-based:
    - Temperature: Celsius (°C)
    - Time: seconds (s)
    - Heat: Watts (W) = Joules/second
    - Thermal capacity: Joules per Kelvin (J/K)
    - Heat transfer: Watts per Kelvin (W/K)
    """
    
    # Container thermal capacity (J/K)
    # Typical: 20m³ container with insulated walls
    # Based on steel walls + air + cargo mass
    container_thermal_capacity: float = 50000.0  # 50 kJ/K
    
    # Cargo thermal capacity (J/K)
    # Varies by cargo type
    cargo_thermal_capacity: float = 100000.0  # 100 kJ/K (typical for vaccines)
    
    # Overall heat transfer coefficient (W/K)
    # UA = U × A where U is heat transfer coefficient (W/m²·K)
    # and A is surface area (m²)
    # Typical insulated container: U ≈ 0.4 W/m²·K, A ≈ 50 m²
    overall_heat_transfer_coefficient: float = 20.0  # W/K
    
    # Refrigeration cooling capacity (W)
    # Typical refrigerated truck: 2000-5000 W
    cooling_capacity: float = 3000.0  # W
    
    # Door opening heat influx (W)
    # When door is open, warm air enters
    # Typical: 500-2000 W depending on door size and ambient conditions
    door_heat_influx: float = 1000.0  # W
    
    # Degraded cooling efficiency (0-1)
    # When compressor is degraded, cooling capacity is reduced
    degraded_cooling_factor: float = 0.5
    
    def get_effective_thermal_capacity(self) -> float:
        """Get total effective thermal capacity (container + cargo)."""
        return self.container_thermal_capacity + self.cargo_thermal_capacity
    
    def get_cooling_rate(self, compressor_state: CompressorState) -> float:
        """Get cooling rate in Watts based on compressor state."""
        if compressor_state == CompressorState.WORKING:
            return self.cooling_capacity
        elif compressor_state == CompressorState.DEGRADED:
            return self.cooling_capacity * self.degraded_cooling_factor
        else:  # OFF or FAILED
            return 0.0
    
    def get_door_heat_load(self, door_state: DoorState, ambient_temp: float, 
                           internal_temp: float) -> float:
        """
        Get door heat influx in Watts.
        
        Heat influx is proportional to temperature difference and door state.
        """
        if door_state != DoorState.OPEN:
            return 0.0
        
        # Heat influx increases with temperature difference
        temp_diff = max(0, ambient_temp - internal_temp)
        return self.door_heat_influx * (temp_diff / 20.0)  # Normalized to 20°C diff


class ThermalModel:
    """
    Simplified lumped thermal model for refrigerated containers.
    
    This model simulates temperature evolution based on:
    - Ambient temperature (external environment)
    - Refrigeration state (compressor working/degraded/failed)
    - Door state (open/closed)
    - Container and cargo thermal properties
    
    The model uses Euler integration with a configurable time step.
    """
    
    def __init__(self, parameters: Optional[ThermalParameters] = None):
        """
        Initialize thermal model with parameters.
        
        Args:
            parameters: Thermal parameters. If None, uses defaults.
        """
        self.parameters = parameters or ThermalParameters()
        self._noise_stddev = 0.1  # Standard deviation for sensor noise (°C)
    
    def calculate_temperature_step(
        self,
        current_temp: float,
        ambient_temp: float,
        compressor_state: CompressorState,
        door_state: DoorState,
        time_step: float
    ) -> float:
        """
        Calculate temperature after a time step using the thermal model.
        
        Equation: C_eff × dT/dt = UA(T_ambient - T) - Q_cooling + Q_door
        
        Rearranged: dT/dt = [UA(T_ambient - T) - Q_cooling + Q_door] / C_eff
        
        Args:
            current_temp: Current internal temperature (°C)
            ambient_temp: External ambient temperature (°C)
            compressor_state: Current compressor state
            door_state: Current door state
            time_step: Time step in seconds
            
        Returns:
            New temperature after time step (°C)
        """
        params = self.parameters
        
        # Effective thermal capacity
        c_eff = params.get_effective_thermal_capacity()
        
        # Heat transfer from ambient (positive when ambient > internal)
        ua_term = params.overall_heat_transfer_coefficient * (ambient_temp - current_temp)
        
        # Cooling from refrigeration (negative, removes heat)
        cooling_rate = params.get_cooling_rate(compressor_state)
        q_cooling = cooling_rate
        
        # Door heat influx (positive, adds heat when door is open)
        q_door = params.get_door_heat_load(door_state, ambient_temp, current_temp)
        
        # Temperature change rate
        dt = (ua_term - q_cooling + q_door) / c_eff
        
        # Update temperature
        new_temp = current_temp + dt * time_step
        
        return new_temp
    
    def simulate_trajectory(
        self,
        initial_temp: float,
        ambient_temp: float,
        compressor_state: CompressorState,
        door_state: DoorState,
        duration: float,
        time_step: float = 1.0
    ) -> list:
        """
        Simulate temperature trajectory over time.
        
        Args:
            initial_temp: Initial internal temperature (°C)
            ambient_temp: External ambient temperature (°C)
            compressor_state: Compressor state throughout simulation
            door_state: Door state throughout simulation
            duration: Total simulation duration (seconds)
            time_step: Time step for integration (seconds)
            
        Returns:
            List of (time, temperature) tuples
        """
        trajectory = []
        temp = initial_temp
        elapsed = 0.0
        
        while elapsed < duration:
            temp = self.calculate_temperature_step(
                temp, ambient_temp, compressor_state, door_state, time_step
            )
            trajectory.append((elapsed, temp))
            elapsed += time_step
        
        return trajectory
    
    def predict_holdover_time(
        self,
        current_temp: float,
        ambient_temp: float,
        compressor_state: CompressorState,
        door_state: DoorState,
        max_temp: float,
        max_duration: float = 3600.0,
        time_step: float = 1.0
    ) -> Optional[float]:
        """
        Predict how long the container can stay below max_temp.
        
        Args:
            current_temp: Current internal temperature (°C)
            ambient_temp: External ambient temperature (°C)
            compressor_state: Current compressor state
            door_state: Current door state
            max_temp: Maximum safe temperature (°C)
            max_duration: Maximum prediction duration (seconds)
            time_step: Time step for simulation (seconds)
            
        Returns:
            Time in seconds until temperature exceeds max_temp, or None if
            temperature never exceeds max_temp within max_duration
        """
        temp = current_temp
        elapsed = 0.0
        
        while elapsed < max_duration:
            temp = self.calculate_temperature_step(
                temp, ambient_temp, compressor_state, door_state, time_step
            )
            
            if temp >= max_temp:
                return elapsed
            
            elapsed += time_step
        
        return None  # Never exceeded max_temp
    
    def add_sensor_noise(self, temperature: float) -> float:
        """
        Add realistic sensor noise to temperature reading.
        
        Args:
            temperature: True temperature (°C)
            
        Returns:
            Temperature with noise (°C)
        """
        import random
        noise = random.gauss(0, self._noise_stddev)
        return temperature + noise
    
    def validate_physics(
        self,
        measured_temp: float,
        predicted_temp: float,
        tolerance: float = 2.0
    ) -> dict:
        """
        Validate measured temperature against physics prediction.
        
        This is used for anomaly detection - if a sensor reports a temperature
        that contradicts the physics model, it may be tampered with.
        
        Args:
            measured_temp: Temperature reported by sensor (°C)
            predicted_temp: Temperature predicted by physics model (°C)
            tolerance: Acceptable deviation (°C)
            
        Returns:
            Dictionary with validation results
        """
        deviation = abs(measured_temp - predicted_temp)
        is_valid = deviation <= tolerance
        
        return {
            "valid": is_valid,
            "deviation": deviation,
            "tolerance": tolerance,
            "reason": (
                f"Measurement within {tolerance}°C of prediction"
                if is_valid
                else f"Measurement deviates {deviation:.2f}°C from prediction"
            )
        }