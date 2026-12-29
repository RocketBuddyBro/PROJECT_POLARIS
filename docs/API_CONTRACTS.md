# POLARIS API Contracts (Phase 3 + Phase 4)

Exact JSON shapes for the UI teammate. Base URL: `http://localhost:8001`.
All Phase 3/4 endpoints are **additive** — existing endpoints, response
fields, and WebSocket envelopes are unchanged (new fields only ever
arrive with defaults).

Conventions:

- `level` / severity values: `low | medium | high | critical`
  (trust levels: `trusted | suspicious | untrusted`).
- Every external-feed payload carries provenance:
  `source` (`live | cached | stale | fallback`), `fetched_at` (ISO),
  `is_stale` (bool). Feeds never hard-fail: offline → `fallback`.
- Endpoints returning `404`: unknown shipment (`GET /api/shipments/{id}/risk`
  and `/recommendations` return `200` with `{"status": "idle", ...}` before
  telemetry arrives).

---

## Phase 4 — New endpoints

### `POST /api/simulation/fast-forward?shipment_id={id}`

Demo-only control that moves an active shipment simulation to the end of
its route so the delivery confirmation can be rehearsed without waiting
for the full journey. Requires `DEMO_MODE=true`; when `AUTH_ENABLED=true`,
the caller must have the `operator` role or higher.

Response `200`:

```json
{
  "status": "arriving",
  "shipment_id": "VAC-CHN-BLR-001",
  "route_progress": 1.0,
  "message": "Demo journey fast-forwarded to the destination"
}
```

- `409` if the shipment simulation has not been started.
- `404` for an unknown shipment.
- The fast-forward action is written to the audit chain.

### Telemetry `route_progress`

New sensor readings include `route_progress`, a number from `0.0` to
`1.0` representing the fraction of route distance completed. Existing
readings may omit it. The dashboard uses this field and the route distance
to represent route completion and confirm arrival alongside GPS position.

### `GET /api/shipments/{id}/queue-status`

Offline-queue status (signal-loss buffering). Safe to poll every second
during the signal-loss demo beat.

```json
{
  "shipment_id": "VAC-CHN-BLR-001",
  "signal_loss_active": false,
  "queued_count": 0,
  "oldest_queued_at": "2026-12-28T12:00:04.123456",
  "newest_queued_at": "2026-12-28T12:00:08.456789",
  "next_sequence_number": 12,
  "total_queued_all_shipments": 3
}
```

- `oldest_queued_at` / `newest_queued_at` / `next_sequence_number`: `null`
  when the queue is empty.
- `queued_count > 0` while `signal_loss_active` → show a "buffering" badge;
  after recovery the queue drains automatically (readings re-deliver over
  the existing `sensor_update` WebSocket in sequence order).
- 404 for unknown shipment.

### `GET /health` (enriched — base fields unchanged)

```json
{
  "status": "healthy",
  "timestamp": "2026-12-28T05:48:53.888511",
  "version": "0.1.0",
  "uptime_seconds": 123.4,
  "queue_depth": 0,
  "active_simulations": 1,
  "last_telemetry_age_seconds": {"VAC-CHN-BLR-001": 1.2, "PRD-MUM-DEL-002": null}
}
```

- `last_telemetry_age_seconds`: seconds since each shipment's newest
  persisted reading (`null` = never); only present when ≤20 shipments.
- Extras are best-effort: the three base keys are guaranteed.

### `POST /api/auth/login`

Request:

```json
{"username": "operator", "password": "demo-operator"}
```

Demo accounts (PBKDF2-hashed; roles `viewer < operator < admin`):

| username   | password         | role     |
|------------|------------------|----------|
| `viewer`   | `demo-viewer`    | viewer   |
| `operator` | `demo-operator`  | operator |
| `admin`    | `demo-admin`     | admin    |

Response `200`:

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9....",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": {"username": "operator", "role": "operator"}
}
```

`401` on bad credentials (`{"detail": "Invalid username or password"}`).
Token: stdlib HS256, JWT-compatible (`Authorization: Bearer <token>`).

### `GET /api/auth/me`

Header: `Authorization: Bearer <token>`. Response `200`:

```json
{
  "username": "operator",
  "role": "operator",
  "issuer": "polaris",
  "expires_at": 1766908800,
  "auth_enabled": false
}
```

`401` when missing/invalid/expired (works regardless of `AUTH_ENABLED`).

### Auth enforcement semantics (`AUTH_ENABLED` flag)

- `AUTH_ENABLED=false` (default): **everything stays open** — existing
  UI code and tests never break. Login/me still work.
- `AUTH_ENABLED=true`: control endpoints require a bearer token + role:
  - `operator+`: `POST /api/simulation/start`, `.../stop`, `.../scenario`,
    `.../fast-forward` (requires `DEMO_MODE=true`),
    `POST /api/alerts/{id}/acknowledge`, `POST /api/shipments`
  - `admin`: `POST /api/demo/reset`
  - `401` missing/invalid token, `403` insufficient role.
  - **Reads and WebSockets stay open** (dashboard never breaks).

Suggested UI: login screen → store token → send `Authorization` header on
control calls → on 401/403 surface "session expired / insufficient role".

### `GET /api/shipments/{id}/reroute-options?max_alternatives=2`

Current route vs alternatives with deltas (consumes OSRM; great-circle
fallback offline). `max_alternatives` clamped to `0..5` (default 2).

```json
{
  "shipment_id": "VAC-CHN-BLR-001",
  "origin": {"lat": 13.0827, "lon": 80.2707, "name": "Chennai Cold Depot"},
  "destination": {"lat": 12.9716, "lon": 77.5946, "name": "Bengaluru Cold Depot"},
  "current_route": {
    "distance_km": 291.4,
    "duration_min": 320.5,
    "coordinates": [[80.2707, 13.0827], [77.5946, 12.9716]]
  },
  "alternatives": [
    {
      "index": 1,
      "distance_km": 310.2,
      "duration_min": 340.0,
      "coordinates": [[80.3, 13.1], [77.6, 12.98]],
      "distance_delta_km": 18.8,
      "duration_delta_min": 19.5
    }
  ],
  "max_alternatives_requested": 2,
  "provenance": {
    "source": "live",
    "fetched_at": "2026-12-28T06:00:00+00:00",
    "is_stale": false
  }
}
```

- `coordinates` are GeoJSON `[lon, lat]` pairs — feed straight to Leaflet
  polylines.
- Offline: `provenance.source == "fallback"`, `is_stale == true`,
  `error` string present, `alternatives == []` (straight-line estimate).
- `503` only if the routing client is missing (never in default deploys).
- The intelligence engine appends a reroute pointer to
  `recommended_action` when overall risk is `high`/`critical` — surface it.

### `POST /api/demo/reset`

Destructive demo reset. **Requires `DEMO_MODE=true`** (else `403`) and —
when auth is enabled — the `admin` role (else 401/403).

Response `200`:

```json
{
  "status": "reset",
  "shipments_seeded": 2,
  "cleared": ["readings", "alerts", "audit_entries", "offline_queue", "shipments"],
  "audit_entry_id": "audit-20261228120000-abcd1234"
}
```

Stops simulations, wipes runtime state, re-seeds both demo shipments
(`VAC-CHN-BLR-001` vaccine + `PRD-MUM-DEL-002` produce, Mumbai→Delhi via
Indore), and opens a fresh audit chain (`demo_reset` entry).

---

## Phase 3 — Endpoints (recap)

### `GET /api/shipments/{id}/risk`

```json
{
  "overall_risk": "low",
  "risk_score": 0.281,
  "confidence": 0.5,
  "recommended_action": "Continue monitoring. … [evidence: cold_chain:1]",
  "contributing_factors": [
    {
      "id": "cold_chain:1",
      "category": "cold_chain | trust | equipment | environmental | route",
      "level": "medium",
      "weight": 0.4375,
      "evidence": {"reason": "…", "…": "domain-specific"}
    }
  ],
  "spoilage": {
    "level": "medium",
    "probability": 0.4,
    "holdover_remaining": 180.0,
    "reason": "…",
    "predicted_temp_1hr": -42.1,
    "temperature_trend": "cooling"
  },
  "trust": {
    "score": 90,
    "level": "trusted",
    "dimensions": {
      "authenticity": {"points": 30, "max_points": 30, "passed": true, "detail": "…"},
      "integrity": {"points": 40, "max_points": 40, "passed": true, "detail": "…"},
      "plausibility": {"points": 20, "max_points": 20, "passed": true, "detail": "…"},
      "freshness": {"points": 10, "max_points": 10, "passed": true, "detail": "…"}
    },
    "factors": {"hmac_valid": true, "…": "…"},
    "caps_applied": [],
    "recommendation": "…"
  }
}
```

`spoilage` / `trust` may be `null` early in a shipment's life;
`404` until the first telemetry is processed. Factor `weight`s sum to 1.0
over the domains that have data.

### `GET /api/shipments/{id}/recommendations`

```json
{
  "shipment_id": "VAC-CHN-BLR-001",
  "recommended_action": "… [evidence: equipment:1 (high: …)]",
  "overall_risk": "high",
  "risk_score": 0.431,
  "confidence": 0.5,
  "cited_evidence": [
    {"id": "cold_chain:1", "category": "cold_chain", "level": "medium", "evidence": {"…": "…"}}
  ]
}
```

### `GET /api/environmental/route/{id}`

```json
{
  "shipment_id": "VAC-CHN-BLR-001",
  "route": [{"lat": 13.0827, "lon": 80.2707, "name": "Chennai Cold Depot"}],
  "weather": {
    "source": "live", "fetched_at": "…", "is_stale": false,
    "data": {"…": "route weather aggregates (temperature, humidity, rain, wind, solar)"}
  },
  "space_weather": {
    "source": "live", "fetched_at": "…", "is_stale": false,
    "data": {"risk_level": "high", "alerts": [], "…": "NOAA SWPC + GNSS heuristic"}
  },
  "environmental_risk": {
    "level": "high",
    "factors": [{"…": "heat/cold/rain/wind/solar/GNSS factors"}],
    "recommendations": ["…"],
    "confidence": 0.85
  }
}
```

---

## WebSocket & audit additions

- `sensor_update` envelope `{type, data, timestamp}` unchanged; `data`
  always includes `signature` (hex HMAC-SHA256) and computed `trust_score`.
  During signal loss, live delivery pauses; buffered readings re-arrive
  over the same stream in sequence order after reconnect.
- Alert types in use: `tamper_detected`, `anomaly`, `equipment_failure`,
  `spoilage_risk` (plus legacy `offline`). `tamper_detected` evidence
  includes `hmac_valid`, `trust_breakdown`, `caps_applied`, `anomalies`.
  Alert payloads may include optional `incident_location` from the triggering
  sensor reading, shaped as `{"lat": number, "lon": number, "name"?: string}`;
  legacy alerts may omit it.
- New audit event types: `telemetry_rejected_replay`,
  `telemetry_sequence_gap`, `telemetry_signature_invalid`,
  `telemetry_queued_offline`, `telemetry_flushed`, `demo_reset`.
  `GET /api/audit/verify` stays valid across all Phase 4 events.
