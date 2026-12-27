# Backend Application Package

This folder contains the FastAPI application layer. It owns startup, shared
runtime state, configuration, and the links between API routes, persistence,
simulation, and WebSocket delivery.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `__init__.py` | Marks `app` as a Python package. | Safe to leave unchanged. |
| `config.py` | Loads environment-backed settings such as database URL and simulation timing. | Add settings here when they are application-wide. Do not hard-code secrets. |
| `main.py` | Creates the FastAPI app, configures CORS, registers routers, manages lifespan, and exposes WebSockets. | Change only when adding/removing application-level services or routes. Preserve lifespan cleanup. |
| `runtime.py` | Coordinates SQLite persistence, simulation callbacks, alerts, audit entries, and WebSocket broadcasts. | Core orchestration file. Changes affect the whole demo; add tests for any behavior change. |

## Dependencies

- FastAPI and Starlette
- Pydantic and Pydantic Settings
- Python standard library
- Local modules under `api/`, `core/`, `db/`, and `models/`

## Safe changes

- Add a new route module and register it in `main.py`.
- Add a new environment-backed setting in `config.py`.
- Add runtime methods when they preserve the existing persistence and broadcast contracts.

## Change with care

- `main.py` lifespan startup/shutdown and `app.state.runtime`
- Runtime callback registration and audit ordering
- CORS settings

Do not change these contracts without updating the API routes, tests, and
frontend at the same time.
