"""Seed-temperature tests: simulations must start in spec.

The start route seeds the box temperature at the midpoint of the cargo's
safe band (``(min_temp + max_temp) / 2.0``) so a healthy shipment never
trips the spoilage rule on its first tick. Previously every shipment
started at the engine's fixed 4.0 °C default — exactly on the produce
band floor (4–12 °C) — which fired a critical ``spoilage_risk`` alert at
t=0: a Thermal Risk marker on the map and a premature Plan B
suggestion with no scenario involved. The vaccine corridor (2–8 °C)
started mid-band and was unaffected, which is why only the produce
shipment showed the false flag.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.api.websocket import manager
from app.config import settings
from app.main import app


class _BroadcastRecorder:
    """Stand-in for the WebSocket broadcast (no clients in tests)."""

    def __init__(self):
        self.calls: list = []

    async def __call__(self, shipment_id, reading):
        self.calls.append((shipment_id, reading.reading_id))


def _pump_tick(runtime, engine, shipment_id):
    """Advance one deterministic tick through the full runtime pipeline."""
    state = engine.get_simulation(shipment_id)
    engine._update_simulation(state)
    reading = engine.generate_telemetry(state)
    asyncio.run(runtime.handle_telemetry(reading))
    return reading


@pytest.mark.parametrize(
    ("shipment_id", "expected_temp"),
    [
        ("VAC-CHN-BLR-001", 5.0),  # vaccine band 2–8 °C  → midpoint 5.0
        ("PRD-MUM-DEL-002", 8.0),  # produce band 4–12 °C → midpoint 8.0
    ],
)
def test_start_seeds_band_midpoint_without_false_spoilage(
    tmp_path, monkeypatch, shipment_id, expected_temp
):
    monkeypatch.setattr(
        settings, "database_url", f"sqlite:///{tmp_path / 'seed.db'}"
    )
    monkeypatch.setattr(manager, "broadcast_telemetry", _BroadcastRecorder())

    with TestClient(app) as client:
        runtime = app.state.runtime
        engine = runtime.engine

        spec = next(
            s
            for s in client.get("/api/shipments").json()
            if s["shipment_id"] == shipment_id
        )["holdover_spec"]

        response = client.post(f"/api/simulation/start?shipment_id={shipment_id}")
        assert response.status_code == 200

        # 1. The engine seeds the band midpoint (tolerance covers at most one
        #    background tick's drift) and the midpoint is inside the safe band.
        state = engine.get_simulation(shipment_id)
        assert state.current_temp == pytest.approx(expected_temp, abs=0.3)
        assert spec["min_temp"] <= expected_temp <= spec["max_temp"]

        # 2. One pumped tick: the first reading stays in spec and no false
        #    spoilage alert fires at t=0.
        reading = _pump_tick(runtime, engine, shipment_id)
        assert spec["min_temp"] <= reading.temperature <= spec["max_temp"]
        spoilage = [
            a
            for a in runtime.list_alerts(shipment_id)
            if a.type.value == "spoilage_risk"
        ]
        assert spoilage == []

        # 3. No premature Plan B suggestion: risk is not high/critical (the
        #    frontend suggestion keys off risk.level ← overall_risk) and no
        #    unacknowledged equipment/tamper alert is open.
        risk = client.get(f"/api/shipments/{shipment_id}/risk").json()
        assert risk["overall_risk"].lower() not in {"high", "critical"}
        open_hazards = [
            a
            for a in runtime.list_alerts(shipment_id)
            if not a.acknowledged
            and a.type.value in {"equipment_failure", "tamper_detected"}
        ]
        assert open_hazards == []

        client.post(f"/api/simulation/stop?shipment_id={shipment_id}")