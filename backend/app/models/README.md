# Pydantic Data Models

This folder defines API and runtime data contracts.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `__init__.py` | Marks the models package. | Safe to leave unchanged. |
| `shipment.py` | Cargo types, status, locations, holdover specs, and shipment schemas. | Contract-sensitive. Update seed JSON and frontend when fields change. |
| `sensor.py` | Sensor readings, door/compressor states, signatures, trust scores, and sequence numbers. | Contract-sensitive. Preserve telemetry field names. |
| `alert.py` | Alert types, severity, evidence, and acknowledgment schema. | Contract-sensitive. Update frontend alert rendering. |
| `audit.py` | Hash-chained audit entry and verification result schemas. | Contract-sensitive. Preserve chain verification fields. |
| `scenario.py` | Scenario definitions and trigger request schema. | Keep IDs/types aligned with `scenarios/demo_scenarios.json`. |

## Dependencies

- Pydantic 2
- Python `datetime` and `enum`

## Change rules

- Prefer additive fields with defaults.
- Do not rename fields without updating storage, routes, frontend, and tests.
- Keep validation constraints aligned with real physical ranges.
- Avoid adding secrets or credentials to model fields.
