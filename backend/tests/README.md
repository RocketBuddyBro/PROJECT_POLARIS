# Backend Tests

This folder verifies the backend's thermal model, runtime orchestration, and
HTTP route integration.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `test_thermal.py` | Tests thermal capacity, cooling, door load, trajectory, holdover, physics validation, and noise. | Update only when thermal behavior intentionally changes. |
| `test_runtime.py` | Tests SQLite persistence, telemetry handling, alert creation, and audit verification. | Add focused cases for runtime behavior changes. |
| `test_api_routes.py` | Tests seeded shipments, simulation start, scenario trigger, and audit verification through FastAPI. | Update when HTTP contracts change. |

## Dependencies

- `pytest`
- `pytest-asyncio` (declared, though current tests use `asyncio.run`)
- FastAPI `TestClient`
- Backend application modules

## Change rules

- Prefer focused tests that fail if the behavior is removed.
- Use temporary directories for database tests.
- Do not use production database paths.
- Run `pytest -q` from `backend/` before accepting changes.
