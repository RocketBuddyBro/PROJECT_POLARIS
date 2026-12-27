# POLARIS

**Space-Connected & Cyber-Resilient Cold-Chain Intelligence**

*Predict, prevent, and verify cold-chain integrity—from farm and pharma depot to last-mile delivery.*

---

## The Problem

Perishable shipments—vaccines, biologics, dairy, and fresh produce—face silent losses from:

- **Heatwaves and extreme weather** degrading refrigeration capacity
- **Highway traffic delays** extending transit beyond safe holdover windows
- **Power outages** at depots and transit hubs
- **Network dead zones** breaking telemetry continuity
- **Unverified sensor logs** hiding tampering, spoofing, or equipment failures

Existing cold-chain systems monitor storage conditions but lack integrated environmental intelligence, predictive risk analysis, cryptographic verification, and offline resilience. The result: billions in annual spoilage, preventable vaccine waste, and compromised patient safety.

---

## The Solution

POLARIS is a software-first operational intelligence and trust platform that combines:

### Live Environmental & Route Intelligence
- Real-time weather ingestion via **Open-Meteo** and **NASA POWER** satellite solar radiation data
- Space-weather and GPS disruption alerts from **NOAA SWPC**
- Highway traffic and routing via **TomTom Traffic API** and **OSRM**
- Active monitoring across transit corridors and cold storage zones

### Physics-Based Spoilage & Holdover Engine
- Models temperature drift, heat-excursion, and accidental freeze-excursion risk per cargo type
- Implements official **WHO Immunization Handbook** holdover specifications (`+2°C to +8°C`, `-15°C to -25°C`)
- Integrates **USDA Handbook 66** produce storage tables for agricultural shipments
- Predicts spoilage probability before violations occur

### Cold-Chain Trust & Tamper Firewall
- Cryptographically signs all telemetry and control commands using **HMAC-SHA256**
- Cross-checks incoming readings against thermal-physics bounds to detect spoofed sensors
- Identifies unauthorized chiller shutdowns and data manipulation attempts
- Persists an **append-only, SHA-256 hash-chained audit trail** for forensic integrity

### Offline-First Edge Sync
- Continues running local spoilage and tamper checks during cellular dead zones or grid outages
- Queues signed events locally with cryptographic provenance
- Reconciles cleanly upon reconnect—no data loss, no trust violations

### Interactive 2D Control Dashboard
- Real-time monitoring of active shipments and multi-zone cold storage
- Live simulation triggers: outage, weather stress, tamper injection
- Automated rerouting recommendations to nearest verified cold depot
- Role-based access control and audit log viewer

---

## Demo Scenario: Chennai Vaccine Transport

Watch POLARIS in action as a refrigerated truck carries vaccines from Chennai to Mumbai:

1. **Normal Transit** — Live telemetry streams temperature (`+4°C`), humidity (`65%`), and GPS position. AI model confirms holdover window intact.

2. **Weather Disruption** — Open-Meteo detects severe storm along route. System predicts 3-hour delay, calculates spoilage risk, recommends reroute via NH-48.

3. **Refrigeration Failure** — Compressor fails at t=30min. Temperature begins rising. Physics engine projects safe holdover exhausted in 45 minutes. System alerts operator and suggests nearest cold depot.

4. **Sensor Tampering** — Attacker attempts to spoof temperature readings (`+4°C` while physics model predicts `+12°C`). Trust firewall flags contradiction, blocks command, logs tamper event.

5. **Offline Recovery** — Truck enters dead zone. Edge mode activates, continues local checks. Upon reconnect, all signed events sync without loss.

**Outcome:** Operator receives predictive alerts with supporting evidence, recommended actions, and a verified audit trail—not just post-hoc notifications.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    POLARIS Platform                          │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐  │
│  │  Simulation  │───▶│  AI/ML       │───▶│  Trust &     │  │
│  │  Engine      │    │  Prediction  │    │  Audit       │  │
│  │              │    │  Engine      │    │  Layer       │  │
│  └──────────────┘    └──────────────┘    └──────────────┘  │
│         │                   │                   │           │
│         │                   │                   │           │
│         ▼                   ▼                   ▼           │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐  │
│  │  Weather &   │    │  Spoilage    │    │  Hash-Chained│  │
│  │  Traffic     │    │  Risk Model  │    │  Audit Log   │  │
│  │  APIs        │    │              │    │              │  │
│  └──────────────┘    └──────────────┘    └──────────────┘  │
│         │                   │                   │           │
│         └───────────────────┴───────────────────┘           │
│                             │                               │
│                             ▼                               │
│                    ┌──────────────┐                        │
│                    │  WebSocket   │                        │
│                    │  Streaming   │                        │
│                    └──────────────┘                        │
│                             │                               │
│                             ▼                               │
│                    ┌──────────────┐                        │
│                    │  React       │                        │
│                    │  Dashboard   │                        │
│                    │  (Leaflet)   │                        │
│                    └──────────────┘                        │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

**Data Flow:**
1. Simulation engine generates realistic sensor data (physics-based, not random)
2. Weather/traffic APIs inject real environmental context
3. AI model predicts spoilage risk and detects anomalies
4. Trust layer verifies cryptographic integrity and physics consistency
5. WebSocket streams updates to React dashboard in real-time

---

## Why POLARIS?

| Existing Approach | POLARIS Advantage |
|-------------------|-------------------|
| Threshold alerts (`temp > 8°C`) | Predictive spoilage modeling with holdover windows |
| Single-source monitoring | Multi-source intelligence (weather + satellite + traffic + physics) |
| Post-hoc notifications | Predictive alerts with recommended actions |
| Unverified sensor data | Cryptographic signing + physics cross-validation |
| Cloud-dependent | Offline-first edge sync for dead zones |
| Static reporting | Interactive simulation and stress testing |

**Differentiator:** POLARIS doesn't just monitor the cold chain—it makes the entire cold chain intelligent, predictive, and trustworthy.

---

## Tech Stack

### Backend
- **Python 3.11+** — Core simulation, AI/ML, trust logic
- **FastAPI** — REST API + WebSocket streaming
- **asyncio** — Continuous simulation loops
- **SQLite / DynamoDB** — Persistent storage (SQLite for dev, DynamoDB for scale)

### Frontend
- **React 18+** — Interactive dashboard
- **Leaflet + react-leaflet** — 2D route and zone visualization
- **Recharts** — Real-time temperature/humidity charts
- **Tailwind CSS** — Styling

### Simulation Engine
- **Custom physics model** — Newton's cooling, thermal dynamics, heat excursion
- **Scenario controller** — YAML/JSON declarative disruption injection
- **WebSocket handler** — Real-time streaming to frontend

### Data Sources
- **Open-Meteo API** — Route weather, precipitation, temperature
- **NASA POWER** — Satellite-derived solar radiation, wind, humidity
- **NOAA SWPC** — Space weather alerts, GPS disruption risk
- **TomTom Traffic API / OSRM** — Highway traffic, routing, delays
- **WHO Immunization Handbook** — Vaccine holdover specifications
- **USDA Handbook 66** — Produce storage standards
- **Tamil Nadu Cold-Storage Directory** — Depot locations

### Security & Persistence
- **HMAC-SHA256** — Telemetry and command signing
- **SHA-256 hash chain** — Append-only audit trail
- **JWT + RBAC** — Authentication and role-based access control
- **Offline sync queue** — Local event buffering with cryptographic provenance

---

## Getting Started

### Prerequisites
- Python 3.11+
- Node.js 18+
- Git

### Setup

```bash
# Clone repository
git clone https://github.com/your-org/PROJECT_POLARIS.git
cd PROJECT_POLARIS

# Backend setup
cd backend
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload

# Frontend setup
cd ../frontend
npm install
npm run dev
```

### Environment Variables
Create `.env` in `backend/`:
```
OPEN_METEO_API_KEY=your_key
NASA_POWER_API_KEY=your_key
TOMTOM_API_KEY=your_key
JWT_SECRET=your_secret
```

---

## Repository Guide

Folder-level `README.md` files explain every source folder, its program files,
dependencies, safe edits, and change boundaries. The central map is
[docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md).

Generated folders (`.venv/`, `node_modules/`, `.pytest_cache/`,
`__pycache__/`, and `dist/`) are intentionally excluded from the guide.

---

## Team

| Name | Role | Responsibilities |
|------|------|------------------|
| *[Team Member 1]* | Core Monitoring | Sensor data pipeline, ingestion, live dashboard |
| *[Team Member 2]* | AI/ML Engine | Spoilage prediction, anomaly detection, trust intelligence |
| *[Team Member 3]* | Security & Trust | Cryptographic signing, tamper detection, audit trail |
| *[Team Member 4]* | Simulation & Scenarios | Physics engine, disruption injection, demo orchestration |
| *[Team Member 5]* | Integration & Demo | Map visualization, alert system, presentation prep |

---

## Built For

Originally built for **KAIROS 2027** and architected as a modular, hardware-agnostic foundation for real-world pharma and agricultural cold-chain operations.

**Target Impact:**
- Reduce vaccine spoilage in emerging markets by 40%
- Enable predictive rerouting for 10,000+ daily shipments
- Provide regulatory-compliant audit trails for GDP/GMP validation

---

## License

[Specify license — e.g., MIT, Apache 2.0, or proprietary]

---

## Acknowledgments

- WHO Immunization in Practice Handbook
- USDA Agricultural Handbook 66
- Open-Meteo, NASA POWER, NOAA SWPC for open data APIs
- KAIROS 2027 for the challenge prompt