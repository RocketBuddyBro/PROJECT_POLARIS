"""Tests for thermal physics model."""

import pytest
from app.core.simulation.thermal import (
    ThermalModel,
    ThermalParameters,
    CompressorState,
    DoorState,
)


class TestThermalParameters:
    """Test thermal parameter calculations."""
    
    def test_effective_thermal_capacity(self):
        """Test effective thermal capacity calculation."""
        params = ThermalParameters()
        expected = params.container_thermal_capacity + params.cargo_thermal_capacity
        assert params.get_effective_thermal_capacity() == expected
    
    def test_cooling_rate_working(self):
        """Test cooling rate when compressor is working."""
        params = ThermalParameters()
        rate = params.get_cooling_rate(CompressorState.WORKING)
        assert rate == params.cooling_capacity
    
    def test_cooling_rate_degraded(self):
        """Test cooling rate when compressor is degraded."""
        params = ThermalParameters()
        rate = params.get_cooling_rate(CompressorState.DEGRADED)
        expected = params.cooling_capacity * params.degraded_cooling_factor
        assert rate == expected
    
    def test_cooling_rate_failed(self):
        """Test cooling rate when compressor is failed."""
        params = ThermalParameters()
        rate = params.get_cooling_rate(CompressorState.FAILED)
        assert rate == 0.0
    
    def test_door_heat_load_closed(self):
        """Test door heat load when door is closed."""
        params = ThermalParameters()
        heat = params.get_door_heat_load(DoorState.CLOSED, 32.0, 4.0)
        assert heat == 0.0
    
    def test_door_heat_load_open(self):
        """Test door heat load when door is open."""
        params = ThermalParameters()
        heat = params.get_door_heat_load(DoorState.OPEN, 32.0, 4.0)
        assert heat > 0.0  # Should have positive heat influx


class TestThermalModel:
    """Test thermal model calculations."""
    
    def test_temperature_stable_with_working_compressor(self):
        """Test that temperature stays stable with working compressor."""
        model = ThermalModel()
        
        # Start at setpoint with ambient hotter
        temp = model.calculate_temperature_step(
            current_temp=4.0,
            ambient_temp=32.0,
            compressor_state=CompressorState.WORKING,
            door_state=DoorState.CLOSED,
            time_step=1.0
        )
        
        # Temperature should remain close to setpoint
        # (may drift slightly due to numerical integration)
        assert 3.0 <= temp <= 5.0
    
    def test_temperature_rises_with_failed_compressor(self):
        """Test that temperature rises when compressor fails."""
        model = ThermalModel()
        
        initial_temp = 4.0
        temps = []
        
        # Simulate for 100 seconds with failed compressor
        temp = initial_temp
        for _ in range(100):
            temp = model.calculate_temperature_step(
                current_temp=temp,
                ambient_temp=32.0,
                compressor_state=CompressorState.FAILED,
                door_state=DoorState.CLOSED,
                time_step=1.0
            )
            temps.append(temp)
        
        # Temperature should be rising
        assert temps[-1] > initial_temp
        assert temps[-1] < 32.0  # But not yet at ambient
    
    def test_temperature_rises_faster_with_door_open(self):
        """Test that temperature rises faster when door is open."""
        model = ThermalModel()
        
        # Simulate with door closed
        temp_closed = 4.0
        for _ in range(60):
            temp_closed = model.calculate_temperature_step(
                current_temp=temp_closed,
                ambient_temp=32.0,
                compressor_state=CompressorState.FAILED,
                door_state=DoorState.CLOSED,
                time_step=1.0
            )
        
        # Simulate with door open
        temp_open = 4.0
        for _ in range(60):
            temp_open = model.calculate_temperature_step(
                current_temp=temp_open,
                ambient_temp=32.0,
                compressor_state=CompressorState.FAILED,
                door_state=DoorState.OPEN,
                time_step=1.0
            )
        
        # Open door should result in higher temperature
        assert temp_open > temp_closed
    
    def test_simulate_trajectory(self):
        """Test trajectory simulation."""
        model = ThermalModel()
        
        trajectory = model.simulate_trajectory(
            initial_temp=4.0,
            ambient_temp=32.0,
            compressor_state=CompressorState.FAILED,
            door_state=DoorState.CLOSED,
            duration=10.0,
            time_step=1.0
        )
        
        # Should have 10 time steps
        assert len(trajectory) == 10
        
        # First point should be at time 0
        assert trajectory[0][0] == 0.0
        
        # Temperature should be rising
        temps = [t for _, t in trajectory]
        assert temps[-1] > temps[0]
    
    def test_predict_holdover_time(self):
        """Test holdover time prediction."""
        model = ThermalModel()
        
        # Predict time until temperature exceeds 8°C
        holdover = model.predict_holdover_time(
            current_temp=4.0,
            ambient_temp=32.0,
            compressor_state=CompressorState.FAILED,
            door_state=DoorState.CLOSED,
            max_temp=8.0,
            max_duration=3600.0
        )
        
        # Should return a time value
        assert holdover is not None
        assert holdover > 0
    
    def test_validate_physics(self):
        """Test physics validation."""
        model = ThermalModel()
        
        # Valid measurement (close to prediction)
        result = model.validate_physics(
            measured_temp=4.2,
            predicted_temp=4.0,
            tolerance=1.0
        )
        assert result["valid"] is True
        
        # Invalid measurement (far from prediction)
        result = model.validate_physics(
            measured_temp=10.0,
            predicted_temp=4.0,
            tolerance=1.0
        )
        assert result["valid"] is False
    
    def test_sensor_noise(self):
        """Test that sensor noise is added."""
        model = ThermalModel()
        
        true_temp = 4.0
        noisy_temps = [model.add_sensor_noise(true_temp) for _ in range(100)]
        
        # Most readings should be close to true temperature
        within_1_degree = sum(1 for t in noisy_temps if abs(t - true_temp) < 1.0)
        assert within_1_degree > 90  # At least 90% within 1 degree


if __name__ == "__main__":
    pytest.main([__file__, "-v"])