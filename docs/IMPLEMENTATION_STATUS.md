# POLARIS Implementation Status

**Last updated:** December 28, 2026 (Phase 3)

## Current Status

The repository now contains a working backend/demo integration, a React 2D dashboard, and the Phase 3
backend intelligence / external-feed / security-trust layer. The implemented slice is suitable for a
local end-to-end demonstration, but it is not yet a production cloud platform.

## Implemented

### Backend and simulation

- FastAPI application with CORS and application lifespan management
- Physics-based thermal model with working, degraded, failed, and off compressor states
- Multi-shipment simulation engine
- Scenario application for cooler failure, door opening, weather stress, tamper, and signal loss
- Real start, stop, and scenario-trigger API behavior
- Telemetry callback connected to WebSocket broadcasting
- Shipment, reading, alert, and audit persistence through SQLite
- Demo shipment seeding from `data/demo_shipments.json`

### External feeds (`backend/app/core/external/`) — Phase 3

- TTL cache with stale-on-error fallback (`cache.py`); every response carries
  `source` (`live` / `cached` / `stale` / `fallback`), `fetched_at`, and `is_stale`
- Open-Meteo weather client (`weather.py`): current, route, and forecast weather
- NASA POWER satellite client (`satellite.py`): solar radiation, temperature, humidity, wind
- NOAA SWPC client (`space_weather.py`): active alerts + GNSS disruption risk heuristic
- OSRM routing client (`routing.py`): driving routes, alternatives, great-circle fallback
- Explicit per-request timeouts from settings; network failures never raise

### Cold-chain intelligence (`backend/app/core/intelligence/`) — Phase 3

- Cargo profiles (`cargo_profiles.py`): vaccine, biologics, dairy, produce, frozen;
  `data/cargo_profiles.json` overrides built-in defaults
- Holdover estimation (`holdover.py`): physics-projected time-to-band-exit
- Spoilage prediction (`spoilage.py`): history-based + trajectory-based risk,
  excursion budgets, trends, 1-hour projections
- Anomaly detection (`anomaly.py`): physics contradictions, >3σ outliers,
  suspiciously flat readings, impossible sudden jumps
- Equipment health (`equipment.py`): failed/degraded compressor, abnormal warming rates
- Environmental risk (`environmental.py`): heat/cold/rain/wind/solar/GNSS factors
- Central engine (`engine.py`): correlates cold-chain, environmental, equipment,
  trust, and route domains; every recommendation cites evidence factor ids

### Security and trust (`backend/app/core/security/`) — Phase 3

- HMAC-SHA256 telemetry signing over canonical sorted JSON (`signing.py`,
  `hmac.compare_digest` verification)
- Replay detection (`replay.py`): per-shipment sequence numbers, stale timestamps,
  sequence-gap (packet-loss) flagging
- Physics cross-validation (`physics_validator.py`): temperature vs. thermal model,
  humidity/door-state consistency
- Explainable trust scoring (`trust.py`): Authenticity 30 / Integrity 40 /
  Plausibility 20 / Freshness 10; conservative caps (invalid HMAC ≤40,
  physics contradiction ≤75, severe contradiction ≤49, replay ≤40);
  levels trusted ≥80 / suspicious 50–79 / untrusted <50
- Runtime pipeline (`runtime.py`): replay → sign/verify → physics → anomaly →
  trust → intelligence assessment → alerting; tamper invariant enforced
  (valid HMAC + physics contradiction ⇒ untrusted)

### REST endpoints — Phase 3

- `GET /api/shipments/{id}/risk` — latest correlated risk assessment
- `GET /api/shipments/{id}/recommendations` — recommended action + cited evidence
- `GET /api/environmental/route/{id}` — route weather + space weather + risk
  (on-demand fetch, cached, graceful fallback; provenance always included)

### Trust and alerting

- Tampered-reading generation with low trust score
- Runtime alert generation for tamper, anomaly, equipment failure, and
  safe-range violations (alert types: `tamper_detected`, `anomaly`,
  `equipment_failure`, `spoilage_risk`)
- Alert acknowledgement and persisted alert state
- SHA-256 hash-chained audit entries (now also records replay rejections,
  sequence gaps, and invalid signatures)
- Audit-chain verification endpoint
- Sensor reading history persisted by shipment

### Dashboard

- React and Vite dashboard
- Leaflet route map
- Live shipment telemetry over WebSocket
- Live temperature, humidity, trust, and sequence display
- Scenario controls
- Alert list
- Audit verification result

### Repository and deployment

- `data/` cargo profiles and demo shipment data
- `scenarios/` declarative demo scenarios
- `deployment/` Docker Compose and Nginx configuration
- GitHub Actions backend test and frontend build workflow

## Validation

The complete backend test suite currently reports:

```text
150 passed
```

The suite covers:

- Thermal model behavior
- SQLite persistence
- Telemetry history
- Tamper alert generation
- Audit-chain verification
- FastAPI simulation control and scenario triggering
- Cargo profiles, holdover, spoilage, anomaly, environmental risk (unit)
- HMAC signing, replay detection, trust scoring, physics validation (unit)
- External API adapters with mocked HTTP (no live internet in tests)
- Intelligence engine correlation and evidence citation
- Security integration: signing at the relay, replay rejection, and the
  valid-HMAC-but-physics-contradiction tamper invariant
- New REST endpoints (risk, recommendations, environmental route)

## Remaining Work

1. JWT authentication and role-based access control.
2. Add a real offline queue and reconnect reconciliation flow.
3. Add full AWS/DynamoDB deployment adapters.
4. Add frontend component and end-to-end browser tests (UI teammate scope).
5. Frontend consumption of the new risk/recommendation/environmental endpoints.
6. Optional: NASA POWER / NOAA SWPC as always-on runtime enrichment
   (currently fetched on demand via `/api/environmental/route/{id}`).

## Known Constraints

- Route interpolation remains linear; OSRM client available but routing is
  not yet wired into the simulation loop.
- The lumped thermal model's aggressive cooling capacity can project
  freeze excursions for healthy vaccine shipments within minutes; this is a
  parameter artifact owned by the physics workstream, flagged honestly by the
  intelligence layer rather than hidden.
- In the prototype the runtime acts as the signing relay (it signs telemetry
  it accepts); device-side signing keys are future work. A valid signature
  proves relay acceptance, never physical truth — physics cross-validation
  and trust scoring exist precisely for that.
- The audit chain is persisted locally.
- Offline signal-loss currently acts as a scenario flag rather than a full local queue.
- The dashboard build requires Node.js 20+ and has not been executed in this environment.