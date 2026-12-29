# PROJECT POLARIS — Credits, Ownership & Attribution

This document accompanies [LICENSE](LICENSE) (MIT License) and records authorship, ownership, and third-party data/API attributions for **PROJECT POLARIS** (built for **KAIROS 2027**).

## Ownership Statement

Each contributor retains copyright ownership over the original source code, tests, documentation, and curated datasets they authored and committed to this repository (as verifiable in the repository's Git commit history). All original contributions are made available publicly under the [MIT License](LICENSE) so hackathon judges, reviewers, and users may freely inspect, clone, run, and evaluate the project without restriction.

Third-party APIs, open-source libraries, and published datasets remain the property of their respective owners and are governed by their original terms and licenses.

---

## Contributor Ownership & Responsibilities

### 1. Chris Darius Fredrick (`RocketBuddyBro`)
**Primary areas:** System architecture, backend Phase 3 & Phase 4 engineering, security/trust firewall, external API integration, multi-route OSRM fallback, launcher & QA integration.
- **Phase 1 foundation:** FastAPI scaffold, Pydantic models (`backend/app/models/`), initial simulation & thermal setup, configuration (`backend/app/config.py`), initial tests.
- **Phase 3 external feeds (`backend/app/core/external/`):** TTL caching layer with stale-on-error fallback (`cache.py`), Open-Meteo (`weather.py`), NASA POWER (`satellite.py`), NOAA SWPC (`space_weather.py`), OSRM (`routing.py`) including smart via-waypoint alternative highway generation & polyline deduplication.
- **Phase 3 intelligence (`backend/app/core/intelligence/`):** `cargo_profiles.py`, `holdover.py`, `spoilage.py`, `anomaly.py`, `environmental.py`, `equipment.py`, and central correlating `engine.py`.
- **Phase 3 security & trust (`backend/app/core/security/`):** HMAC-SHA256 canonical signing (`signing.py`), replay & gap detection (`replay.py`), 4-dimension trust scoring (`trust.py`), and cross-sensor consistency checks (`compressor_thermal_consistency`, `gps_movement` scaled by demo speed multiplier).
- **Phase 4 resilience, auth & ops:** SQLite `offline_queue` with reconnect flush & dedup, stdlib HS256 JWT-compatible auth + PBKDF2 demo users + RBAC (`backend/app/core/auth/`), dynamic depot loader (`backend/app/core/logistics/depots.py`), `GET /api/simulation/status`, `POST /api/shipments/{id}/reroute` (Emergency Divert + Re-route + `restore_original` + mid-route OSRM connector splice), `DEMO_MODE`-gated `POST /api/demo/reset`, `data/demo_shipments_extra.json`.
- **Outbound alerts & secret hygiene:** optional Discord/Telegram webhook dispatcher (`backend/app/core/notifications/webhook.py`), `frontend/.env.example`, hardened `.gitignore`.
- **Frontend wiring & QA:** Passes 1–4 API/WS wiring, automatic in-map hazard popups (`hazardMarkers.js`), Emergency Divert & Re-route steppers, arrival auto-stop handling, light/dark theme contrast fixes, `TrustFirewall` & `TelemetryCharts` fixes.
- **Tooling & docs:** one-command launchers (`run.ps1`, `run.cmd`), `README.md`, `docs/PROJECT_GUIDE.md`, `docs/API_CONTRACTS.md`, `docs/demo_script.md`, Docker Compose/Dockerfile fixes, and unit/integration/E2E test suites.

### 2. Mugilan Srinivasan
**Primary areas:** Modular React control-room dashboard, multi-theme visual design, frontend test suites, journey progress & depot-checkpoint workflows.
- **Modular dashboard (`frontend/src/components/`, `hooks/`, `services/`):** `AlertPanel.jsx`, `AuditCard.jsx`, `ControlBar.jsx`, `EnvironmentalStrip.jsx`, `RiskPanel.jsx`, `ShipmentMap.jsx`, `TelemetryCharts.jsx`, `TelemetryOverview.jsx`, `TrustFirewall.jsx`, `useDashboard.js`, `useReconnectSocket.js`, `api.js`.
- **4-theme UI redesign (`frontend/src/styles.css`):** Light, Dark, Hacker terminal, and Aurora themes, dark map tile styling, and `docs/UI_REDESIGN_REPORT.md`.
- **Journey & arrival UX:** distance-based `JourneyProgress.jsx`, audit integrity & destination/depot arrival celebration modals, demo speed slider & fast-forward controls, travelled-route trimming.
- **Resume & sequence fixes:** telemetry sequence continuation on simulation restart, depot-to-destination resume (`depot_reached` checkpoint & automatic main journey continuation).
- **Frontend test suites:** Vitest (`App.test.jsx`, setup) and Playwright E2E configuration & specs (`frontend/tests/e2e/dashboard.spec.js`), plus `PROJECT_SESSION_REPORT.md`.

### 3. Varun Prasad M (`VarunPrasath181`)
**Primary areas:** Real environmental, space-weather, corridor, and cold-chain reference datasets (`data/`).
- `data/nasa_power_route.json` — real NASA POWER daily solar irradiance, temperature, humidity, and wind route datasets.
- `data/weather_fallback.json` — Open-Meteo route weather fallback snapshots.
- `data/space_weather_fallback.json` — NOAA SWPC space-weather alert fallback examples.
- `data/cargo_profiles.json` — verified/cited cargo storage limits (WHO, FSSAI, USDA Handbook 66) with honest disclaimers.
- `data/cold_depots.json` — named Tamil Nadu cold-storage facilities with verification status notes.
- `data/reefer_specs.json` — real refrigerated truck body & cooling unit specifications and standards.
- `data/reefer_telemetry_sample.csv` & `data/reefer_telemetry_metadata.json` — cited 6-record multi-sensor cold-chain temperature excerpt (`arXiv:2103.12895`) with documented limitations.

### 4. Harish V (`EMINENCE`)
**Primary areas:** Thermal physics modeling, physics validation hardening, compressor `OFF`-state consistency, and CI compatibility.
- `backend/app/core/simulation/thermal.py` — upgraded exact exponential thermal solver, thermostat modeling, ambient/solar/cargo heat contributions.
- `backend/app/core/security/physics_validator.py` — added `temperature_rate` and `frozen_reading` validation checks with uncertainty bounds.
- `backend/app/models/sensor.py` — added `CompressorStatus.OFF` enum state.
- `OFF`-state pipeline fix across simulation telemetry, holdover estimation, anomaly detection, intelligence engine, and equipment monitoring (`tests/test_compressor_off_telemetry.py`).
- `.github/workflows/backend.yml` — SHA-256 repository checkout (`actions/checkout@v7`) and Node 24 CI compatibility fix.

### 5. U Tushar Karthik (`Fir3TK`)
**Primary areas:** Phase 2 full-stack integration, persistence, initial dashboard, and dependency reproducibility.
- SQLite persistence layer (`backend/app/db/storage.py`), initial `runtime.py` wiring, and Phase 2 route/runtime tests.
- Initial React/Vite/Leaflet dashboard scaffold and Docker/Nginx deployment configs (`deployment/`).
- Reproducible frontend installs (`frontend/package-lock.json`, `npm ci` workflow & Dockerfile updates).
- Repository reorganization and documentation guidance (`docs/PROJECT_STRUCTURE.md`).

---

## Third-Party APIs, Libraries & Datasets

- **Open-Meteo** — open weather API (`https://open-meteo.com/`)
- **NASA POWER** — solar & meteorological satellite data (`https://power.larc.nasa.gov/`)
- **NOAA SWPC** — space weather alerts (`https://www.swpc.noaa.gov/`)
- **OSRM / OpenStreetMap** — open routing & map tiles (`https://router.project-osrm.org/`, `https://www.openstreetmap.org/`)
- **WHO Immunization in Practice** — vaccine storage guidance (`+2°C` to `+8°C`)
- **FSSAI** — refrigerated dairy and frozen food storage requirements
- **USDA Agricultural Handbook 66** — commercial fresh-produce storage guidelines
- **Cold Chain Strawberry Sensor Dataset** — `NifferLi/cold-chain-strawberry-sensors` ([HuggingFace](https://huggingface.co/datasets/NifferLi/cold-chain-strawberry-sensors) / [arXiv:2103.12895](https://arxiv.org/abs/2103.12895))
- **Open-source frameworks:** FastAPI, Pydantic, httpx, pytest, React, Vite, Leaflet, Vitest, Playwright
