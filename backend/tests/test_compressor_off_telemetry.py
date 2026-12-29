
from app.core.simulation.thermal import CompressorState
from app.models.sensor import CompressorStatus

from test_scenarios_e2e import SID, _runtime


def test_compressor_off_is_reported_as_off(tmp_path, monkeypatch):
    runtime, engine, _ = _runtime(tmp_path, monkeypatch)

    state = engine.simulations[SID]
    state.compressor_state = CompressorState.OFF

    reading = engine.generate_telemetry(state)

    assert reading.compressor_status == CompressorStatus.OFF
