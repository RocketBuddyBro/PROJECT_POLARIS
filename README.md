# POLARIS

**Space-Connected & Cyber-Resilient Cold-Chain Trust Platform**

> **POLARIS catches falsified cold-chain telemetry that passes every checksum.**  
> *Cryptographic integrity proves who sent a reading. Physics and cross-sensor fusion prove whether it is true.*

Built for **KAIROS 2027** — a hardware-agnostic, offline-first operational intelligence and data-trust platform, demonstrated on pharmaceutical and fresh-produce cold chains.

---

## Verification Snapshot

| Suite | Status |
|---|---|
| Backend (`pytest` from `backend/`) | **303 passed** |
| Frontend unit (`vitest` from `frontend/`) | **98 passed** |
| Browser E2E (`playwright` from `frontend/`) | **5 passed** |
| Production build (`vite build`) | **Clean** |
| External core stack | **100% API-key-free** |

---

## The Problem

Perishable shipments — vaccines, biologics, dairy, and fresh produce — suffer silent losses from heatwaves, route delays, compressor failures, cellular dead zones, and **falsified sensor records**.

Most cold-chain tools only alert *after* temperature crosses a static threshold (`temp > 8°C`). Even worse, cryptographic signing alone cannot stop a compromised sensor or insider from signing a **plausible lie** (e.g., reporting `+4°C` while the refrigeration unit is failing).

---

## What POLARIS Actually Does

- **Trust Firewall & Fraud Detection (`backend/app/core/security/`)**
  - Signs telemetry with **HMAC-SHA256** over canonical sorted JSON (`hmac.compare_digest` verification).
  - Runs **replay detection** (per-shipment sequence numbers, timestamp ordering, packet-loss gap alerts).
  - Cross-checks readings with a **physics & cross-sensor validator** (`temperature`, `temperature_rate`, `frozen_reading`, `humidity`, `door_consistency`, `compressor_thermal_consistency`, and `gps_movement` scaled by demo speed).
  - Scores every reading on an explainable **0–100 scale** across 4 dimensions: **Authenticity (30)** · **Integrity (40)** · **Plausibility (20)** · **Freshness (10)**.
  - **Core invariant:** a valid HMAC signature can **never** rescue a physically contradictory reading.

- **Cold-Chain Intelligence & Thermal Physics (`backend/app/core/intelligence/`, `simulation/`)**
  - Exact exponential lumped thermal model with **thermostat setpoint control**, ambient/solar heat load, and cargo-specific profiles (`vaccine`, `biologics`, `dairy`, `produce`, `frozen`).
  - Projects two-sided **holdover remaining** (heat and freeze excursions), spoilage risk, anomalies, and equipment health.
  - Correlates cold-chain, trust, equipment, environmental, and route risks into an explainable verdict with cited evidence IDs.

- **Space-Connected Environmental & Route Intelligence (`backend/app/core/external/`)**
  - **Open-Meteo** — route weather, temperature, precipitation, wind, solar radiation *(600 s TTL cache)*.
  - **NASA POWER** — satellite-derived solar irradiance and meteorological data *(3600 s TTL cache)*.
  - **NOAA SWPC** — space-weather alerts and GNSS disruption risk *(3600 s TTL cache)*.
  - **OSRM** — real road routing with smart **via-waypoint alternative highways** (deduplicated) and straight-line haversine fallback *(300 s TTL cache)*.
  - Every external feed degrades gracefully offline and tags provenance (`live` · `cached` · `stale` · `fallback`).

- **Live Emergency Divert & Re-route (`backend/app/core/logistics/`, `simulation/engine.py`)**
  - **Emergency Divert** (`◀ / ▶` stepper): dynamically ranks corridor cold depots by haversine distance from live truck GPS, diverts onto real road geometry, holds at the depot checkpoint (`depot_reached`), and resumes cleanly to the **true original destination**.
  - **Re-route** (`◀ / ▶` stepper): previews and applies alternate OSRM highways to the original destination — splicing a real road connector leg mid-route so the truck never backtracks or teleports overland.

- **Offline-First Resilience, Audit Chain & RBAC**
  - Buffers readings in SQLite (`offline_queue`) during `signal_loss`, flushes in sequence order on reconnect, deduplicates via replay protection, and preserves the **append-only SHA-256 hash-chained audit trail**.
  - Optional **HS256 JWT-compatible Auth & RBAC** (`AUTH_ENABLED=false` by default for frictionless demos; `viewer < operator < admin`).
  - Optional outbound **Discord / Telegram webhook** alerts on `tamper_detected` and `equipment_failure` with cooldown.

- **Multi-Theme Control Room Dashboard (`frontend/`)**
  - React 18 + Vite 8 + Leaflet 2D map with automatic **in-map hazard markers & popups** (driven purely by internal alerts, not fake buttons).
  - Custom rolling SVG temperature (with safe-band shading) & humidity charts, distance-based `JourneyProgress`, `TrustFirewall` 4-bar breakdown, `RiskPanel`, `EnvironmentalStrip`, live alerts with acknowledge, two-step `Reset demo`, `Audit Integrity` modal, and delivery/depot confirmation popups.
  - 6 built-in themes: **Light** · **Dark** · **Hacker terminal** · **Aurora** · **Ocean blue** · **Sunset**.

---

## Architecture

```mermaid
flowchart LR
    subgraph EXT["External Feeds (API-Key-Free, TTL Cached)"]
        OM["Open-Meteo\n(Weather)"]
        NP["NASA POWER\n(Solar Load)"]
        SW["NOAA SWPC\n(Space Weather)"]
        OSRM["OSRM\n(Road Routing + Alternatives)"]
    end

    subgraph SIM["Simulation & Logistics"]
        ENG["Simulation Engine\n(Polyline + Auto-Stop)"]
        THM["Thermal Model\n(Thermostat + Solar)"]
        DEP["Cold Depot Loader\n(Dynamic Nearest)"]
        ENG --> THM
        ENG --> DEP
    end

    subgraph SEC["Trust Firewall & Intelligence"]
        RPL["Replay Detector"]
        HMAC["HMAC-SHA256 Signer"]
        PHY["Physics & Cross-Sensor\nValidator"]
        TRS["4D Trust Scorer\n(0–100)"]
        INT["POLARIS Intelligence\nEngine"]
        RPL --> HMAC --> PHY --> TRS --> INT
    end

    subgraph PERSIST["Persistence, Audit & Alerts"]
        DB[("SQLite Store\n+ Offline Queue")]
        AUD["SHA-256 Hash-Chained\nAudit Log"]
        WH["Discord / Telegram\nWebhook (Optional)"]
    end

    subgraph API["FastAPI + WebSockets"]
        REST["REST API\n(Auth/RBAC Optional)"]
        WS["WS Streaming\n(Telemetry & Alerts)"]
    end

    UI["React + Vite + Leaflet\nControl Room Dashboard\n(6 Themes)"]

    EXT --> ENG
    EXT --> INT
    ENG --> RPL
    INT --> DB
    INT --> AUD
    INT --> WH
    DB --> REST
    AUD --> REST
    INT --> WS
    REST --> UI
    WS --> UI
```

---

## Seeded Demo Corridors

| Shipment ID | Cargo | Corridor | Safe Band |
|---|---|---|---|
| `VAC-CHN-BLR-001` | Vaccine | **Chennai → Bengaluru** | `+2°C` to `+8°C` (default) |
| `PRD-MUM-DEL-002` | Fresh Produce | **Mumbai → Delhi** (via Indore) | `+4°C` to `+12°C` |

### 2-Minute Demo Flow
1. **Tamper Catch (Lead Beat)** — Start `VAC-CHN-BLR-001`, trigger **Sensor tamper**: reading stays cryptographically signed (`HMAC VALID`) yet fails physics cross-validation → Trust collapses → `tamper_detected` alert & map hazard marker.
2. **Equipment Failure → Emergency Divert** — Trigger **Cooler failure**: risk escalates immediately to `CRITICAL` → click **Divert** in the Emergency Divert stepper → truck visibly diverts along real OSRM roads to the nearest cold depot → `route_diverted` appended to audit chain.
3. **Google-Maps-Style Re-route** — Cycle `◀ / ▶` on the **Re-route** stepper to preview alternate highways and click **Apply route** to join cleanly via a real road connector leg.
4. **Offline Queue & Reconnect** — Trigger **Signal loss**: topbar badge switches to `SIGNAL LOSS · N queued`; readings buffer in SQLite and flush in sequence order on recovery.
5. **Audit Verification & Clean Reset** — Click **Verify audit chain** → `VALID` (SHA-256 hash linkage checked). Click **Reset demo** (two-step confirm) to return cleanly to the seeded baseline.

---

## Quickstart (Zero API Keys Required)

### Option A — One-Command Windows Launcher (Recommended)
```powershell
git clone https://github.com/RocketBuddyBro/PROJECT_POLARIS.git
cd PROJECT_POLARIS
.\run.cmd
```
- `run.cmd` runs `run.ps1` with `-ExecutionPolicy Bypass` from any directory.
- Automatically picks a compatible Python (`3.12 → 3.13 → 3.11 → 3.14 → 3.15`), rebuilds `backend/venv` if needed, installs dependencies, starts FastAPI (`:8001`, `DEMO_MODE=true`) and Vite (`:4173`), and opens the dashboard.
- After `git pull`, use `.\run.cmd -Force` to restart running servers with the latest code.

### Option B — Manual Setup
**Prerequisites:** Python 3.11+ (3.12 recommended), Node.js 20.19+ or 22.12+, Git.

```bash
# Backend
cd backend
python -m venv venv
# Windows: venv\Scripts\activate   |   macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
DEMO_MODE=true uvicorn app.main:app --host 127.0.0.1 --port 8001

# Frontend (new terminal)
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 4173 --strictPort
```

Open `http://127.0.0.1:4173` (dashboard) or `http://127.0.0.1:8001/docs` (Swagger API docs).

### Optional Environment Variables
Core feeds work with **no `.env` file and no API keys**. For optional features (Discord/Telegram webhooks, `AUTH_ENABLED=true`, `VITE_CARTO_API_KEY`, or custom HMAC secrets), copy:
- `backend/.env.example` → `backend/.env`
- `frontend/.env.example` → `frontend/.env`

All `.env` / `.env.*` files are gitignored (only `.env.example` templates are committed).

---

## Running Tests

```bash
# Backend (run from backend/ so pyproject.toml asyncio settings apply)
cd backend
pytest -q

# Frontend unit, build, and Playwright E2E
cd frontend
npm test
npm run build
npx playwright test
```

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, Pydantic v2, `httpx`, `asyncio`, SQLite, WebSockets
- **Frontend:** React 18, Vite 8, Leaflet + `react-leaflet`, custom rolling SVG charts, custom 6-theme CSS
- **Testing:** `pytest` / `pytest-asyncio`, Vitest, Testing Library, Playwright (Chromium)
- **External Data & APIs:** Open-Meteo, NASA POWER, NOAA SWPC, OSRM, OpenStreetMap
- **Security:** HMAC-SHA256 telemetry signing, replay detection, SHA-256 hash-chained audit trail, optional HS256 JWT + RBAC (`AUTH_ENABLED=true`)
- **Deployment:** Docker / Docker Compose / Nginx (`deployment/`), GitHub Actions CI (`.github/workflows/backend.yml`)

---

## Data & Literature Citations

- **WHO Immunization in Practice** — refrigerated vaccine storage guidance (`+2°C` to `+8°C`).
- **FSSAI Food Hygiene & Storage Requirements** — dairy (`≤4°C`) and frozen (`≤-18°C`) guidelines.
- **USDA Agricultural Handbook 66** — commercial fresh-produce storage reference.
- **Cold Chain Strawberry Sensor Dataset** — real published multi-position temperature excerpt ([HuggingFace](https://huggingface.co/datasets/NifferLi/cold-chain-strawberry-sensors) / [arXiv:2103.12895](https://arxiv.org/abs/2103.12895)) stored in `data/reefer_telemetry_sample.csv`.
- **Note on corridor depots:** `data/cold_depots.json` lists named facilities whose exact coordinates are marked `unverified`; built-in corridor coordinates used for live Plan B diversion are explicitly tagged `coordinate_status: "approximate"`.

---

## Repository Guide

See [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md), [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md), [docs/API_CONTRACTS.md](docs/API_CONTRACTS.md), and [docs/demo_script.md](docs/demo_script.md).

---

## Contributors

- **Chris Darius Fredrick** (`RocketBuddyBro`) — architecture, Phase 3 intelligence/external/security pipeline, Phase 4 offline queue/auth/rerouting/demo ops, cross-sensor validation, webhooks, launcher scripts, QA & integration
- **Mugilan S** — modular React control-room dashboard, 6-theme UI redesign, Vitest & Playwright tests, depot-checkpoint resume & journey progress bar
- **Varun Prasath M** (`VarunPrasath181`) — real environmental & cold-chain datasets (`data/nasa_power_route.json`, `weather_fallback.json`, `space_weather_fallback.json`, `cargo_profiles.json`, `cold_depots.json`, `reefer_specs.json`, `reefer_telemetry_sample.csv`)
- **Harish.V** (`EMINENCE`) — thermal physics solver, physics rate/frozen-reading checks, `CompressorStatus.OFF` pipeline fixes, CI SHA-256 & Node 24 fixes
- **U. Tushar Karthick** (`Fir3TK`) — Phase 2 integration, SQLite persistence, initial dashboard, lockfile & reproducibility

---

## Built For

**KAIROS 2027** — architected as a modular, hardware-agnostic foundation for real-world pharmaceutical and agricultural cold-chain trust.

## License

Released under the [Apache License, Version 2.0](LICENSE) (see also [NOTICE](NOTICE)). Each contributor retains copyright ownership strictly over their own authored contributions; see [CREDITS.md](CREDITS.md) for the detailed per-contributor ownership breakdown and third-party attributions.
