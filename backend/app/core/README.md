# Backend Core Package

This folder contains domain-oriented logic. It should not depend on FastAPI
request objects or frontend concerns.

## Files and subfolders

| Item | Purpose | Change safety |
|---|---|---|
| `__init__.py` | Marks the core package. | Safe to leave unchanged. |
| `simulation/` | Physics and scenario simulation engine. | High-impact domain code; test all changes. |
| `external/` | Reserved for weather, traffic, and space-weather adapters. | Placeholder; no implementation yet. |
| `intelligence/` | Reserved for spoilage, risk, and anomaly models. | Placeholder; no implementation yet. |
| `security/` | Reserved for signing, replay detection, and trust logic. | Placeholder; no implementation yet. |

## Dependencies

- Python standard library
- Pydantic models from `app/models`
- Simulation-specific dependencies documented in `simulation/README.md`

## Change rules

- Keep domain logic independent from FastAPI.
- Do not place route or WebSocket concerns here.
- Preserve existing public method names unless all callers and tests are updated.
- Empty placeholder folders should remain until a real adapter or engine is
  implemented.
