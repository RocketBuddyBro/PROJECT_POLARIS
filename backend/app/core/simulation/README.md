# Simulation Core

This folder implements the current physics-based demo simulation.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `__init__.py` | Marks the simulation package. | Safe to leave unchanged. |
| `thermal.py` | Lumped thermal model, compressor/door states, sensor noise, holdover prediction, and physics validation. | High-risk scientific/domain code. Preserve units and formulas; update tests with every behavior change. |
| `engine.py` | Manages active shipments, route progress, scenarios, telemetry generation, and async callbacks. | High-impact runtime code. Preserve callback and state contracts. |

## Dependencies

- Python standard library: `asyncio`, `datetime`, `uuid`, `dataclasses`
- Pydantic shipment and sensor models

## Change rules

- Temperatures are Celsius and time steps are seconds.
- Keep `ThermalModel` independent of the API and persistence layers.
- Do not replace physics with random-only behavior.
- Scenario effects must reset deterministically when a scenario expires.
- Any change to telemetry fields requires frontend, storage, and tests to be
  updated together.
