# POLARIS Project Guide

This guide provides a comprehensive overview of the POLARIS repository structure, ownership, and change guidelines.

---

## Repository Structure

### Top-Level Layout

| Folder | Responsibility |
|--------|----------------|
| `backend/` | FastAPI application, domain simulation, persistence, and tests |
| `frontend/` | React/Vite dashboard |
| `data/` | Seed shipments and cargo reference profiles |
| `scenarios/` | Declarative demo disruption scenarios |
| `deployment/` | Local Docker/Compose/Nginx deployment |
| `docs/` | Implementation status and project documentation |
| `.github/workflows/` | Backend and frontend validation CI |

---

## Backend Architecture

### Application Layer (`backend/app/`)

| File | Purpose | Change Safety |
|------|---------|---------------|
| `__init__.py` | Marks `app` as a Python package | Safe to leave unchanged |
| `config.py` | Loads environment-backed settings (database URL, simulation timing) | Add settings here for app-wide config. Do not hard-code secrets |
| `main.py` | Creates FastAPI app, configures CORS, registers routers, manages lifespan, exposes WebSockets | Change only when adding/removing app-level services. Preserve lifespan cleanup |
| `runtime.py` | Coordinates SQLite persistence, simulation callbacks, alerts, audit entries, WebSocket broadcasts | **Core orchestration file.** Changes affect the whole demo; add tests for any behavior change |

### API Layer (`backend/app/api/`)

| Component | Purpose | Change Rules |
|-----------|---------|--------------|
| `websocket.py` | Maintains shipment, alert, and simulation WebSocket connections; broadcasts JSON messages | Preserve message `type` and `data` shapes. Keep WebSocket message shapes backward-compatible |
| `routes/` | HTTP endpoint modules (shipments, simulation, alerts, audit, health) | Keep routes thin; delegate business logic to `app.runtime` |

**Dependencies:** FastAPI, Pydantic sensor models, Python `asyncio` and `json`

**Change Rules:**
- Do not put persistence or simulation logic inside `websocket.py`
- Handle disconnects and remove stale connections
- Use `app.runtime` for business operations rather than direct database access

### Core Domain Logic (`backend/app/core/`)

| Component | Purpose | Change Safety |
|-----------|---------|---------------|
| `simulation/` | Physics and scenario simulation engine | **High-impact domain code; test all changes** |
| `external/` | Reserved for weather, traffic, and space-weather adapters | Placeholder; no implementation yet |
| `intelligence/` | Reserved for spoilage, risk, and anomaly models | Placeholder; no implementation yet |
| `security/` | Reserved for signing, replay detection, and trust logic | Placeholder; no implementation yet |

**Dependencies:** Python standard library, Pydantic models from `app/models`

**Change Rules:**
- Keep domain logic independent from FastAPI
- Do not place route or WebSocket concerns here
- Preserve existing public method names unless all callers and tests are updated
- Empty placeholder folders should remain until a real adapter or engine is implemented

### Data Layer (`backend/app/db/`)

| Component | Purpose |
|-----------|---------|
| `storage.py` | SQLite persistence for shipments, readings, alerts, and audit entries |

**Change Rules:**
- Maintain SQLite table/schema definitions
- Preserve JSON serialization contracts
- Add indexes for performance when needed

### Models (`backend/app/models/`)

Pydantic contracts for:
- `shipment.py` — Shipment, cargo types, holdover specs
- `sensor.py` — Sensor readings, compressor states
- `alert.py` — Alert types, severity levels
- `audit.py` — Audit entries, verification results
- `scenario.py` — Disruption scenario definitions

**Change Rules:**
- Preserve field names and validation rules
- Add new fields with defaults for backward compatibility
- Update tests when changing model contracts

### Tests (`backend/tests/`)

| File | Purpose |
|------|---------|
| `test_thermal.py` | Thermal physics model unit tests (13 tests) |
| `test_api_routes.py` | API integration tests |
| `test_runtime.py` | Runtime logic tests |

**Validation:**
```bash
cd backend
pytest -q
```

---

## Frontend Architecture

### Structure (`frontend/`)

| File | Purpose |
|------|---------|
| `src/App.jsx` | Main React dashboard component (205 lines) |
| `src/main.jsx` | React entry point |
| `src/styles.css` | Dashboard styling |
| `index.html` | HTML template |
| `package.json` | Dependencies and scripts |
| `package-lock.json` | Dependency lock file (985 lines) |
| `vite.config.js` | Vite build configuration |

### Dependencies

**Runtime:**
- React 18.3.1
- React DOM 18.3.1
- Leaflet 1.9.4 (maps)
- React-Leaflet 4.2.1

**Development:**
- Vite 8.4.6 (build tool)
- @vitejs/plugin-react 6.4.0

### Features

- **Interactive map** — Leaflet map showing shipment route and truck position
- **Real-time telemetry** — WebSocket connection to backend
- **Scenario triggers** — Compressor failure, weather stress, sensor tamper, signal loss
- **Alert panel** — Active alerts display
- **Audit verification** — Check audit chain integrity

### Validation

```bash
cd frontend
npm ci
npm run build
```

---

## Data & Scenarios

### Demo Data (`data/`)

| File | Purpose |
|------|---------|
| `demo_shipments.json` | Chennai → Bengaluru vaccine shipment |
| `cargo_profiles.json` | Cargo type definitions and holdover specs |

### Scenarios (`scenarios/`)

| File | Purpose |
|------|---------|
| `demo_scenarios.json` | 5 demo scenarios: compressor failure, door open, weather stress, sensor tamper, signal loss |

---

## Deployment

### Docker Setup (`deployment/`)

| File | Purpose |
|------|---------|
| `docker-compose.yml` | Docker Compose for backend + frontend |
| `backend.Dockerfile` | Backend container definition |
| `nginx.conf` | Nginx configuration for production |

### CI/CD (`.github/workflows/`)

| File | Purpose |
|------|---------|
| `backend.yml` | GitHub Actions workflow for backend tests |

---

## Change Guidelines

### ✅ Safe to Change

- UI presentation and CSS
- Test fixtures and new focused tests
- Documentation
- New additive JSON fields with defaults
- New route modules when registered and tested

### ⚠️ Change with Care

- Pydantic field names and validation
- WebSocket message shapes
- Scenario IDs and effect keys
- Simulation state transitions
- SQLite table/data JSON contracts
- Audit hash payload construction

### 🚫 Do Not Touch Without Understanding the Full Flow

- `backend/app/runtime.py` orchestration and callback ordering
- `backend/app/core/simulation/thermal.py` formulas and units
- Audit hash construction and verification
- Database table/schema definitions
- Application lifespan startup and shutdown

---

## Key Principles

1. **Integration before feature quantity** — Ensure components work together before adding more
2. **Real functionality before visual demonstrations** — Physics-based simulation, not random noise
3. **Explainable intelligence** — Document assumptions and derivation logic
4. **Security designed into architecture** — HMAC signing, audit chains, trust scoring
5. **External APIs with caching and fallbacks** — Graceful degradation when APIs fail
6. **All critical operations must be testable** — Unit tests, integration tests, E2E tests
7. **Modular and maintainable architecture** — Clear separation of concerns
8. **Avoid unnecessary abstractions** — Keep it simple for the 8-day timeline
9. **Compatibility between local dev and AWS** — Design for both environments

---

## Development Workflow

### Backend Development

```bash
cd backend

# Install dependencies
pip install -r requirements.txt

# Run server
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload

# Run tests
pytest -q

# Run specific test
pytest tests/test_thermal.py -v
```

### Frontend Development

```bash
cd frontend

# Install dependencies
npm ci

# Run dev server
npm run dev

# Build for production
npm run build

# Preview production build
npm run preview
```

### Full Stack Development

```bash
# Terminal 1: Backend
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload

# Terminal 2: Frontend
cd frontend
npm run dev

# Access:
# Backend API: http://localhost:8001
# API Docs: http://localhost:8001/docs
# Frontend: http://localhost:5173
```

---

## Architecture Principles

### Thermal Physics Model

The simulation uses a lumped thermal model:

```
C_eff × dT/dt = UA(T_ambient - T) - Q_cooling + Q_door
```

**Parameters:**
- `C_eff` — Effective thermal capacity (J/K)
- `UA` — Overall heat transfer coefficient (W/K)
- `T_ambient` — External ambient temperature (°C)
- `T` — Internal temperature (°C)
- `Q_cooling` — Refrigeration cooling capacity (W)
- `Q_door` — Door-opening heat influx (W)

**Note:** Parameter values are based on typical refrigerated transport literature and are approximations for simulation purposes.

### Audit Chain

Append-only, hash-chained audit trail:
- Each entry includes `previous_hash` and `hash`
- Hash computed from canonical JSON of entry data
- Chain verification checks hash linkage and content integrity

### Trust Scoring

Dimensions:
1. **Authenticity** — HMAC signature validity
2. **Integrity** — Physics consistency
3. **Plausibility** — Statistical anomaly detection
4. **Freshness** — Sequence number and timestamp validation

**Important:** A valid HMAC does not prove physical truth. Physics cross-validation is required.

---

## Demo Scenarios

### Scenario 1: Normal Operation
- Normal refrigeration
- Stable internal temperature
- Normal telemetry
- No significant environmental risk

### Scenario 2: Environmental Disruption
- Weather conditions deteriorate along route
- Route risk increases
- Intelligence engine explains additional exposure

### Scenario 3: Refrigeration Failure
- Compressor fails
- Internal temperature rises according to thermal model
- Holdover estimate decreases
- Shipment risk increases

### Scenario 4: Sensor Tampering
- Manipulated telemetry introduced
- Cryptographic or physical-consistency detection
- Confidence in affected data reduced
- Security alert generated

### Scenario 5: Connectivity Loss
- Telemetry delivery interrupted
- Queued events preserved
- Historical events reconciled after reconnection
- Event ordering and duplicates detected

---

## Troubleshooting

### Backend Won't Start

```bash
# Check Python version
python --version  # Should be 3.12+

# Reinstall dependencies
pip install -r requirements.txt --force-reinstall

# Check database
# SQLite database should be created automatically
```

### Frontend Won't Build

```bash
# Clear node_modules and reinstall
rm -rf node_modules package-lock.json
npm ci

# Check Node version
node --version  # Should be 18+
```

### WebSocket Not Connecting

- Check backend is running on port 8001
- Check CORS settings in `backend/app/main.py`
- Check browser console for errors
- Verify WebSocket URL in frontend

### Tests Failing

```bash
# Run with verbose output
pytest -vv

# Run specific test
pytest tests/test_thermal.py::TestThermalModel::test_temperature_stable_with_working_compressor -v
```

---

## Contributing

1. **Inspect existing code** before making changes
2. **Run tests** before and after changes
3. **Update documentation** when adding features
4. **Write descriptive commit messages**
5. **Keep changes focused** — one feature per commit
6. **Test integration** — ensure components work together

---

## Resources

- **FastAPI Docs:** https://fastapi.tiangolo.com/
- **React Docs:** https://react.dev/
- **Leaflet Docs:** https://leafletjs.com/
- **Vite Docs:** https://vitejs.dev/
- **Pydantic Docs:** https://docs.pydantic.dev/

---

**Last Updated:** December 28, 2026  
**Version:** 0.1.0  
**Status:** Phase 2 — Integration Complete