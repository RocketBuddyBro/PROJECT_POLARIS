# POLARIS Demo Script (KAIROS 2027)

A beat-by-beat narrative for the hackathon demo. Every beat lists the
**action**, the **expected result**, the **talking point**, and a
**fallback** if something misbehaves live. The E2E suite
(`backend/tests/test_scenarios_e2e.py`) rehearses every beat
automatically — run it before demo day.

---

## Pre-demo checklist (T-15 min)

1. `cd backend && py -3.12 -m pytest -q` → all green (rehearsal).
2. Start backend: `py -3.12 -m uvicorn app.main:app --host 0.0.0.0 --port 8001`
   with `DEMO_MODE=true` in the environment (enables the reset beat).
3. Start the dashboard (UI teammate).
4. Optional pristine state: `POST /api/demo/reset` (wipes readings,
   alerts, audit, queue; re-seeds both demo shipments).
5. Check internet: the environmental beat uses live Open-Meteo/NOAA
   feeds; without internet it degrades to `source: "fallback"` and the
   talking point still works (provenance is the feature).

## Cast

| Beat | Scenario | Alert expected | Trust outcome |
|---|---|---|---|
| 1. Healthy ops | — | none | trusted |
| 2. Equipment failure | `compressor_failure` | `equipment_failure` (critical) | trusted (honest failure) |
| 3. Sensor tamper | `compressor_failure` → `sensor_tamper` | `tamper_detected` (critical) | **untrusted despite valid HMAC** |
| 4. Signal loss | `signal_loss` | — (telemetry buffers) | queue drains on reconnect |
| 5. Security moment | `AUTH_ENABLED=true` + login | 401/403 enforcement | RBAC proven |
| 6. Environmental IQ | route endpoint | — | live weather + GNSS risk |

---

## Beat 1 — Healthy cold chain (30 s)

**Action:** Start `VAC-CHN-BLR-001`. Dashboard shows live temperature,
humidity, trust, sequence number. Open `GET /api/shipments/VAC-CHN-BLR-001/risk`.

**Expected:** `overall_risk: low`, trust `trusted`, recommendations cite
evidence ids (`[evidence: cold_chain:1 ...]`).

**Talking point:** "Every recommendation cites the exact evidence factor
it derived from — no black-box scores. Physics-based holdover projection,
not thresholds."

**Fallback:** If the risk endpoint returns `{"status": "idle"}`, telemetry
hasn't flowed yet — wait one tick (2 s) and refresh.

## Beat 2 — Compressor failure (60 s)

**Action:** Trigger `compressor_failure`.

**Expected:** `equipment_failure` alert (critical). Readings honestly
report `compressor_status: failed`; trust stays high — the system does
*not* cry wolf on a device that tells the truth about a failure.

**Talking point:** "Distinguishing equipment failure from sensor
dishonesty is the core trust problem in cold chain. An honest failed
compressor is an operations problem; a lying sensor is a security
incident. POLARIS treats them differently."

**Fallback:** None needed — status-driven alert fires on the first tick.

## Beat 3 — The tamper invariant (90 s) — the headline moment

**Action:** With the compressor still failing (cargo genuinely warming),
trigger `sensor_tamper`. The device now reports a fake "safe" 4.0 °C.

**Expected:** `tamper_detected` (critical) with evidence
`hmac_valid: true` — the message reads *"valid signature — physically
inconsistent"*. Risk assessment shows trust level `untrusted` with the
severe-contradiction cap applied (`caps_applied` in evidence).

**Talking point:** "This is the demo's thesis: a cryptographically
*valid* signature proves the relay accepted the message — it can never
prove physical truth. HMAC authenticity (30) + integrity (40) + physics
plausibility (20) + freshness (10); a severe physics contradiction caps
trust below the untrusted threshold no matter how good the signature is.
The flat-reading anomaly detector also catches the suspiciously perfect
'exactly 4.0 °C' pattern."

**Fallback:** If no contradiction fires (cargo never warmed enough),
pre-run `compressor_failure` for ~10 s first so the true temperature
diverges from the fake 4.0 °C report. The invariant is unit-tested
(`test_security_integration.py::test_valid_hmac_but_physics_contradiction_is_flagged`).

## Beat 4 — Signal loss & the offline queue (90 s)

**Action:** Trigger `signal_loss`. Watch `GET /api/shipments/VAC-CHN-BLR-001/queue-status`
(or the dashboard badge if wired): `queued_count` climbs while the live
telemetry stream pauses. Also show `/health` → `queue_depth`.

**Expected:** Readings are still processed and persisted (backend
intelligence keeps working) but not broadcast live; audit log fills with
`telemetry_queued_offline`. When the scenario expires (~180 s, or force
it), the next reading triggers a flush: buffered readings re-deliver in
sequence order, `telemetry_flushed` audits the counts, and
`GET /api/audit/verify` still returns `valid: true`.

**Talking point:** "Resilience is a security property. Buffering survives
connectivity loss, replay detection deduplicates on reconnect, and the
hash-chained audit trail stays verifiable across the whole episode."

**Fallback:** For time, shorten the wait: the flush happens on the first
reading after the scenario expires; or reset and re-run with a shorter
duration via the scenario API `overrides`.

## Beat 5 — Security moment: auth & RBAC (60 s)

**Action:** Restart backend with `AUTH_ENABLED=true`. Show:
- `POST /api/simulation/start` without a token → **401**.
- Login as `viewer` / `demo-viewer` → token → try start → **403**.
- Login as `operator` / `demo-operator` → start works.
- `GET /api/shipments` still open (reads never break the dashboard).

**Talking point:** "Zero-dependency HS256 JWT-compatible tokens and
PBKDF2-hashed demo accounts — stdlib only, no exotic crypto deps.
Role hierarchy viewer < operator < admin; control endpoints protected,
observability open. The flag defaults off so demos and integrations
never break."

**Fallback:** Keep the server running with auth OFF for all other beats;
flip it only for this 60-second moment (or demo via curl screenshots).

## Beat 6 — Environmental intelligence (60 s)

**Action:** `GET /api/environmental/route/VAC-CHN-BLR-001` and
`GET /api/shipments/VAC-CHN-BLR-001/reroute-options`.

**Expected:** Route weather (Open-Meteo), space-weather GNSS risk (NOAA
SWPC — currently reporting high disruption risk), assessed
environmental risk with factors; reroute options with distance/time
deltas vs the current route. Every payload carries `source`,
`fetched_at`, `is_stale`.

**Talking point:** "Space weather is a routing constraint, not trivia —
GNSS disruption degrades positioning exactly when you need it. All
feeds are provenance-stamped and degrade gracefully: offline demo still
works via the stale/fallback path."

**Fallback:** No internet → `source: "fallback"` with the same shape;
point at the `is_stale` flag as the feature it is.

---

## Closing line

"POLARIS doesn't just monitor a cold chain — it validates the *truth*
of the telemetry (physics + HMAC + trust scoring), survives hostile
environments (replay, signal loss, space weather), and explains every
decision with cited evidence."

## Known honest caveats (say them before judges find them)

- The runtime is the signing relay in this prototype (device-side keys
  are future work); a valid signature proves relay acceptance, never
  physical truth — which is exactly why physics cross-validation exists.
- The lumped thermal model's aggressive cooling can project freeze
  excursions for healthy vaccine shipments within minutes; the
  intelligence layer surfaces this honestly (`cold_chain: medium`)
  instead of hiding it. Parameter ownership: physics workstream.
- Audit chain and replay state are local/in-memory (single-node
  prototype scope).
