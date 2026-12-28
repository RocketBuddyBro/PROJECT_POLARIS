# POLARIS Implementation Status

**Last updated:** December 28, 2026 (Phase 4 + frontend dashboard)

## Current Status

The repository now contains a working backend/demo integration, a React 2D dashboard, the Phase 3
backend intelligence / external-feed / security-trust layer, and the Phase 4 resilience / auth /
demo-reliability layer (offline queue with reconnect reconciliation, RBAC, rerouting intelligence,
demo hardening, deployment fixes). The implemented slice is suitable for a local end-to-end
demonstration, but it is not yet a production cloud platform.

## Implemented

### Backend and simulation

- FastAPI application with CORS and application lifespan management
- Physics-based thermal model with working, degraded, failed, and off compressor states
- Multi-shipment simulation engine
- Scenario application for cooler failure, door opening, weather stress, tamper, and signal loss
- Real start, stop, and scenario-trigger API behavior
- Telemetry callback connected to WebSocket broadcasting
- Shipment, reading, alert, and audit persistence through SQLite
- Demo shipment seeding from `data/demo_shipments.json` plus the additive
  `data/demo_shipments_extra.json` (produce, Mumbai→Delhi via Indore)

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

### Resilience, auth & demo ops — Phase 4

- **Offline queue + reconnect reconciliation** (`runtime.py`, `db/storage.py`):
  readings during signal loss are still processed/persisted/assessed but
  buffered in an additive `offline_queue` table instead of broadcast live
  (audit: `telemetry_queued_offline`); on recovery the queue flushes in
  sequence order, reconciled against the replay detector
  (`is_sequence_accepted`), with `telemetry_flushed` counts audited.
  New: `GET /api/shipments/{id}/queue-status`; `/health` enriched with
  uptime, queue depth, active simulations, per-shipment telemetry age.
- **Auth/RBAC** (`core/auth/`, `api/routes/auth.py`): zero-dependency
  HS256 JWT-compatible tokens (stdlib `hmac`/`hashlib`/`base64`) and
  PBKDF2-hashed demo accounts (viewer/operator/admin). `AUTH_ENABLED`
  defaults to false (demo-safe); when enabled, control endpoints enforce
  bearer tokens + role hierarchy (operator+: simulation/scenario/alert-ack/
  shipment-create; admin: demo reset). Reads and WebSockets stay open.
  New: `POST /api/auth/login`, `GET /api/auth/me`.
- **Rerouting intelligence**: `GET /api/shipments/{id}/reroute-options`
  (current vs OSRM alternatives with distance/time deltas, GeoJSON
  coordinates, provenance; great-circle fallback offline). The engine
  appends a reroute decision point to recommendations at high/critical risk.
- **Demo hardening**: `POST /api/demo/reset` (DEMO_MODE-gated, destructive:
  stop sims, wipe runtime tables, re-seed, fresh audit chain);
  `docs/demo_script.md` judge narrative rehearsed by the E2E suite.
- **E2E scenario harness** (`tests/test_scenarios_e2e.py`): drives all five
  real demo scenarios through the full pipeline with a fast pumped loop —
  doubles as the automated demo rehearsal.
- **Deployment**: docker-compose env passthrough + backend healthcheck +
  `service_healthy` gating; fixed `backend.Dockerfile` package-copy bug
  (`COPY backend/app ./app` flattened the package, breaking
  `uvicorn app.main:app`); CI split into separate `backend-tests` and
  `frontend-build` jobs so WIP frontend breaks can't mask backend results.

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

- Modular React/Vite control-room dashboard with responsive dark theme
- Leaflet route map colored by current risk level
- Live WebSocket telemetry with reconnect indicators and alert polling/streaming
- Rolling temperature chart with cargo safe-range band and humidity chart
- Simulation start/stop, scenario controls, compressor/door state, and holdover countdown
- Demo-only fast-forward control for rehearsing destination arrival
- Delivery confirmation dialog on destination GPS telemetry
- Risk/recommendation and environmental panels with explicit optional-service fallbacks
- Trust component breakdown with physical-plausibility warning support
- Live alerts with acknowledgement and prominent audit-chain VALID/BROKEN state
- Audit-integrity verification dialog with explicit valid/failed result
- Vitest component coverage and Playwright Chromium browser coverage
- **Frontend wiring passes 1–4 complete** (UI ↔ live-backend, each pass
  unit-tested, E2E-mocked, and live-smoked):
  - Pass 1 — core live loop: FastAPI `detail` error parsing, explicit
    start/stop running state, Stop gated on live telemetry
  - Pass 2 — offline-queue badge (`queue-status` polling with signal-loss
    states) + reroute map: OSRM alternatives as Leaflet polylines
    (GeoJSON → Leaflet conversion), distance/time deltas, provenance chips
  - Pass 3 — auth & RBAC: bearer-token storage with `Authorization`
    injection, `/me` session restore + stale-token cleanup, themed
    sign-in dialog, role badges, 401/403 notices on control actions;
    `AUTH_ENABLED=false` stays login-wall-free
  - Pass 4 — demo reset: confirmed `POST /api/demo/reset` control that
    wipes client state, reloads reseeded shipments, and re-verifies the
    fresh audit chain; demo-mode-disabled vs RBAC 403 kept distinct

### Repository and deployment

- `data/` cargo profiles and demo shipment data
- `scenarios/` declarative demo scenarios
- `deployment/` Docker Compose and Nginx configuration
- GitHub Actions backend test and frontend build workflow

## Validation

The complete backend test suite currently reports:

```text
204 passed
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
- Phase 3 REST endpoints (risk, recommendations, environmental route)
- WebSocket envelope compatibility + signed telemetry over the wire
- Phase 4: offline queue buffering, flush ordering, replay-detector
  reconciliation, queue-status endpoint, enriched health
- Phase 4: E2E harness driving all five demo scenarios (effects apply,
  expire, and reset cleanly; tamper invariant; signal-loss beat)
- Phase 4: token round-trip/expiry/tamper rejection, PBKDF2 users,
  login/me, AUTH_ENABLED flag semantics (open vs enforced), role hierarchy
- Phase 4: reroute options with mocked OSRM + graceful fallback, engine
  reroute decision point; demo seeding, gated reset, admin-only reset
- Route interpolation: piecewise-linear fallback through every waypoint
  (incl. intermediate checkpoints), cumulative-distance interpolation along
  OSRM road geometry when available, geometry resolved once per simulation
  start (no per-tick fetches), offline/fallback-source resilience

Live smoke verification (port 8001, isolated DB): all Phase 4 endpoints
return correct statuses; signal-loss beat buffers readings (queue depth
visible in `/health` and `queue-status`); demo reset restores pristine
state with a valid fresh audit chain; reroute-options serves live OSRM
data with provenance.

Frontend validation:

```text
npm ci                 passed
npm run build          passed
npm test               31 passed
npx playwright test    4 passed (hermetic API mocks)
npm audit               0 vulnerabilities
```

Frontend live smokes (passes 1–4, real backend on 8001 + Vite): core loop
with real telemetry, signal-loss queue climb, live OSRM reroute deltas,
`AUTH_ENABLED=true` RBAC flow (401 → viewer 403 → operator 200 → session
restore), and `DEMO_MODE=true` reset returning a pristine state with a
valid fresh audit chain.

## Remaining Work

1. AWS/DynamoDB deployment adapters (only if deployment requires).
2. Frontend-to-live-backend browser integration coverage; current browser tests mock service responses.
3. Device-side signing keys (today the runtime is the signing relay).
4. Optional: NASA POWER / NOAA SWPC as always-on runtime enrichment
   (currently fetched on demand via `/api/environmental/route/{id}`).

## Known Constraints

- Route interpolation follows the OSRM road polyline when the shared cached
  client resolves real geometry (once per simulation start); when OSRM is
  unreachable it degrades to piecewise-linear through every route waypoint,
  including intermediate checkpoints. Progress remains time-based
  (`elapsed / 36000`), not distance/speed-based.
- The lumped thermal model's aggressive cooling capacity can project
  freeze excursions for healthy vaccine shipments within minutes; this is a
  parameter artifact owned by the physics workstream, flagged honestly by the
  intelligence layer rather than hidden.
- In the prototype the runtime acts as the signing relay (it signs telemetry
  it accepts); device-side signing keys are future work. A valid signature
  proves relay acceptance, never physical truth — physics cross-validation
  and trust scoring exist precisely for that.
- The audit chain is persisted locally.
- The offline queue is server-side buffering of simulated telemetry; a real
  deployment needs a device-side store-and-forward queue with the same
  reconciliation semantics.
- Demo credentials are documented in `docs/demo_script.md` and
  `core/auth/users.py` — demo-only, not production secrets.
- The docker-compose/Dockerfile changes are inspection-verified (no Docker
  daemon in the dev environment); the CI workflow split is standard
  GitHub Actions syntax.
- Risk assessments are unavailable until the first telemetry reading has been processed; the dashboard shows a local estimate in that interval.
- Environmental data may be cached, stale, or fallback depending on external feed availability; the dashboard surfaces that provenance.
- The production frontend build was verified with the current Vite 8 toolchain.
