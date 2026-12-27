# POLARIS Project Structure

This guide maps the repository and identifies which folders are safe to edit.
Generated folders such as `.venv/`, `node_modules/`, `.pytest_cache/`,
`__pycache__/`, and `dist/` are intentionally excluded.

## Top-level layout

| Folder | Responsibility |
|---|---|
| `backend/` | FastAPI application, domain simulation, persistence, and tests |
| `frontend/` | React/Vite dashboard |
| `data/` | Seed shipments and cargo reference profiles |
| `scenarios/` | Declarative demo disruption scenarios |
| `deployment/` | Local Docker/Compose/Nginx deployment |
| `docs/` | Implementation status and repository guidance |
| `.github/workflows/` | Backend and frontend validation CI |

## Backend ownership

- `backend/app/main.py`: application startup and route registration
- `backend/app/runtime.py`: application orchestration and shared runtime state
- `backend/app/api/`: HTTP and WebSocket transport
- `backend/app/core/simulation/`: thermal and scenario domain logic
- `backend/app/db/`: SQLite persistence
- `backend/app/models/`: Pydantic contracts
- `backend/app/core/external/`: future live provider adapters
- `backend/app/core/intelligence/`: future risk/spoilage models
- `backend/app/core/security/`: future signing/authentication logic
- `backend/tests/`: backend test suite

## Change boundaries

### Safe to change

- UI presentation and CSS
- Test fixtures and new focused tests
- Documentation
- New additive JSON fields with defaults
- New route modules when registered and tested

### Change with care

- Pydantic field names and validation
- WebSocket message shapes
- Scenario IDs and effect keys
- Simulation state transitions
- SQLite table/data JSON contracts
- Audit hash payload construction

### Do not touch without understanding the full flow

- `backend/app/runtime.py` orchestration and callback ordering
- `backend/app/core/simulation/thermal.py` formulas and units
- Audit hash construction and verification
- Database table/schema definitions
- Application lifespan startup and shutdown

## Validation

Run from `backend/`:

```bash
pytest -q
```

Run from `frontend/`:

```bash
npm install
npm run build
```
