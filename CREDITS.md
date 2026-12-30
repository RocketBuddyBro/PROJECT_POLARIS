# PROJECT POLARIS — Credits, Ownership & Attribution

This document accompanies [LICENSE](LICENSE) (Apache License, Version 2.0) and [NOTICE](NOTICE), with responsibilities separated as follows:

- **`LICENSE`:** Legal licensing terms governing use, modification, and redistribution.
- **`NOTICE`:** Applicable third-party attribution notices for distribution.
- **`CREDITS.md`:** Contributor attribution, engineering contributions, reproducible activity statistics, and historical attribution records for **PROJECT POLARIS** (built for **KAIROS 2027**).

This record is structured in detail to ensure **fairness, transparency, and proper recognition for all the work contributed by every member of the team** — code, testing, physics, datasets, documentation, and presentation deliverables alike.

---

## Individual Ownership Statement

- Each contributor retains copyright in the original work they independently authored, subject to applicable law, third-party rights, and any separate agreements.
- Git history, commits, pull requests, and `git blame` provide supporting evidence of contributions, but are not definitive legal determinations of authorship or ownership.
- No contributor claims authorship of another contributor's independently authored work.
- Collaborative, modified, or third-party-derived contributions remain subject to their underlying authorship and licensing circumstances.
- Original contributions intentionally submitted and authorised for inclusion in this repository are made available under the [Apache License, Version 2.0](LICENSE), subject to applicable agreements and licensing statements.
- Repository hosting or ownership under the `RocketBuddyBro/PROJECT_POLARIS` account does **not** automatically transfer copyright over other contributors' independently authored work.
- **Attribution-history transparency:** Changes to contributor attribution should be traceable to repository evidence or documented contributor agreement, and historical attribution records should not be silently rewritten.

*Disclaimer: This document is an attribution and transparency record, not legal advice or a conclusive legal determination of authorship or ownership.*

---

## Repository Licensing & Attribution

- **Repository license:** **PROJECT POLARIS** is licensed under the **Apache License, Version 2.0** — see [LICENSE](LICENSE) for the governing legal terms.
- **Third-party notices & provenance:** Refer to [NOTICE](NOTICE) for applicable third-party attribution notices and [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) for detailed data provenance, feed terms, and installed dependency licenses.
- **Document precedence:** `CREDITS.md` records contributor context and repository activity; it does **not** replace, modify, or amend `LICENSE` or `NOTICE`.
- **No legal guarantee from statistics:** Contribution counts and LOC statistics are supporting repository activity measurements, not definitive legal determinations of authorship or copyright ownership.

> **Audit Note (`LICENSE` text & `b4febe0`):** The initial local Apache 2.0 `LICENSE` draft had wording deviations in Sections 6, 7, 9, and the Appendix; prior to commit, `LICENSE` was replaced with the exact verbatim official text from `https://www.apache.org/licenses/LICENSE-2.0.txt` (with project copyright recorded in [NOTICE](NOTICE)). Prior commit `b4febe0` on `origin/main` also recorded an earlier MIT `LICENSE` draft before the Apache 2.0 transition; Git history is preserved without rewriting.

---

## Contributor Attribution & Responsibilities

*Subsystem descriptions below reflect primary areas of contribution and do not automatically establish sole authorship of every line within shared files. Original implementation, later modifications, integration, bug fixes, verification/testing, and documentation are distinguished where traceable.*

### 1. Chris Darius Fredrick (`RocketBuddyBro`)
**Primary areas:** Repository initialization, foundational framework & backend base code, system architecture, Phase 3 & Phase 4 engineering, security/trust firewall, external API integration, multi-route OSRM fallback, CI/Docker hardening, launcher scripts, documentation consolidation, & QA integration.
- **Repository initialization & Phase 1 foundation (`8c2fa46`, `8e77d3a`):**
  - Created the repository layout (`backend/`, `frontend/`, `docs/`, `scenarios/`, `data/`), `.gitignore`, `backend/pyproject.toml`, `backend/requirements.txt`, and `backend/.env.example`.
  - Built the initial FastAPI application (`backend/app/main.py`), environment-backed configuration (`backend/app/config.py`), and WebSocket connection/broadcast manager (`backend/app/api/websocket.py`).
  - Built the core REST API route modules: `health.py`, `shipments.py`, `simulation.py`, `alerts.py`, and `audit.py` under `backend/app/api/routes/`.
  - Authored all core Pydantic domain models (`backend/app/models/shipment.py`, `sensor.py`, `alert.py`, `audit.py`, `scenario.py`).
  - Authored the initial simulation engine (`backend/app/core/simulation/engine.py`), initial lumped thermal model (`backend/app/core/simulation/thermal.py`), and unit test suite (`backend/tests/test_thermal.py`).
- **Documentation consolidation & technical docs:** consolidated 20 folder-level READMEs into `docs/PROJECT_GUIDE.md` (`51da54c`), authored `docs/API_CONTRACTS.md`, `docs/demo_script.md`, `docs/DATA_SOURCES.md`, rewrote `README.md` with the Mermaid architecture diagram, and maintained `docs/IMPLEMENTATION_STATUS.md`.
- **Phase 3 external feeds (`backend/app/core/external/`):** TTL caching layer with stale-on-error fallback (`cache.py`), Open-Meteo (`weather.py`), NASA POWER (`satellite.py`), NOAA SWPC (`space_weather.py`), OSRM (`routing.py`) including smart via-waypoint alternative highway generation & polyline deduplication.
- **Phase 3 intelligence (`backend/app/core/intelligence/`):** `cargo_profiles.py`, `holdover.py`, `spoilage.py`, `anomaly.py`, `environmental.py`, `equipment.py`, and central correlating `engine.py`.
- **Phase 3 security & trust (`backend/app/core/security/`):** HMAC-SHA256 canonical signing (`signing.py`), replay & gap detection (`replay.py`), 4-dimension trust scoring (`trust.py`), and cross-sensor consistency checks (`compressor_thermal_consistency`, `gps_movement` scaled by demo speed multiplier).
- **Phase 4 resilience, auth & ops:** SQLite `offline_queue` with reconnect flush & dedup, stdlib HS256 JWT-compatible auth + PBKDF2 demo users + RBAC (`backend/app/core/auth/`), dynamic depot loader (`backend/app/core/logistics/depots.py`), `GET /api/simulation/status`, `POST /api/shipments/{id}/reroute` (Emergency Divert + Re-route + `restore_original` + mid-route OSRM connector splice), `DEMO_MODE`-gated `POST /api/demo/reset`, `data/demo_shipments_extra.json`.
- **CI, Docker, outbound alerts & secret hygiene:** split `.github/workflows/backend.yml` into separate `backend-tests` / `frontend-build` jobs, fixed `deployment/backend.Dockerfile` `COPY` path, added `deployment/docker-compose.yml` env passthrough & healthcheck, optional Discord/Telegram webhook dispatcher (`backend/app/core/notifications/webhook.py`), `frontend/.env.example`, and hardened `.gitignore`.
- **Frontend wiring & QA:** Passes 1–4 API/WS wiring, automatic in-map hazard popups (`hazardMarkers.js`), Emergency Divert & Re-route steppers, arrival auto-stop handling, light/dark theme contrast fixes, `TrustFirewall` & `TelemetryCharts` fixes, and Escape-key / `speed_multiplier` poller fixes.
- **Detailed verification & bug-fix contributions:**
  - `backend/app/core/notifications/webhook.py`, `backend/tests/test_cross_sensor_and_webhook.py`
  - `backend/app/api/routes/intelligence.py` (`/risk`, `/recommendations`, `/environmental/route`, `/nearby-depots`, `/reroute-options`, `POST /reroute`)
  - `backend/app/api/routes/auth.py`, `backend/app/api/routes/demo.py`, `GET /api/simulation/status`
  - `backend/app/core/simulation/engine.py` (polyline interpolation, mid-route OSRM connector splice, `original_destination` preservation, arrival auto-stop)
  - `backend/tests/test_routing_alternatives.py`, `test_route_interpolation.py`, `test_arrival_auto_stop.py`, `test_seed_temperature.py`, `test_thermostat_setpoint.py`, `test_idle_intelligence.py`, `test_scenarios_e2e.py`, `test_auth.py`, `test_demo_ops.py`, `test_offline_queue.py`, `test_reroute_extensions.py`
  - `frontend/src/utils/hazardMarkers.js`, `frontend/src/components/AuthControl.jsx`, `frontend/src/components/AuditCard.test.jsx`, `frontend/src/components/ControlBar.test.jsx`, `frontend/src/components/ShipmentMap.test.jsx`
  - Recent fixes & test repairs: diverted-leg distance calibration (`9c5517f`), hazard-beacon cycling refactor (`8fe55f0`), `incident_location` tamper fixture (`9da96f9`), and `MapContainer` `className` mock forwarding (`5a7da06`)
  - `run.ps1`, `run.cmd`, `frontend/.env.example`, `LICENSE`, `NOTICE`, `CREDITS.md`, `README.md`

### 2. Mugilan S
**Primary areas:** Modular React control-room dashboard, multi-theme visual design, frontend test suites, journey progress & depot-checkpoint workflows.
- **Modular dashboard (`frontend/src/components/`, `hooks/`, `services/`):** `AlertPanel.jsx`, `AuditCard.jsx`, `ControlBar.jsx`, `EnvironmentalStrip.jsx`, `RiskPanel.jsx`, `ShipmentMap.jsx`, `TelemetryCharts.jsx`, `TelemetryOverview.jsx`, `TrustFirewall.jsx`, `useDashboard.js`, `useReconnectSocket.js`, `api.js`.
- **6-theme UI redesign (`frontend/src/styles.css`):** Light, Dark, Hacker terminal, Aurora, **Ocean blue** (`f44308a`), and **Sunset** (`d89c365`) themes, dark/ocean map tile styling, and `docs/UI_REDESIGN_REPORT.md`.
- **Journey & arrival UX:** distance-based `JourneyProgress.jsx`, audit integrity & destination/depot arrival celebration modals, demo speed slider & fast-forward controls, travelled-route trimming.
- **Resume, sequence & scenario fixes:** telemetry sequence continuation on simulation restart, depot-to-destination resume (`depot_reached` checkpoint & automatic main journey continuation — e.g., `d9eed24`, `22b830b`), truck motion under simultaneous triggers (`369c15e`), risk-level progression (`09adba7`), and door-opening behavior (`3570308`).
- **Frontend test suites:** Vitest (`App.test.jsx`, setup) and Playwright E2E configuration & specs (`frontend/tests/e2e/dashboard.spec.js`), plus `PROJECT_SESSION_REPORT.md`.
- *Co-authorship note:* Three commits (`c8f9c4c`, `8e1e419`, `c801ec4`) carry `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>`. Two duplicate commits (`4e7e3d4`, `98489e6`) share identical `git patch-id --stable` hashes with `c8f9c4c` and `8e1e419` and are excluded from LOC statistics below.

### 3. Varun Prasath M (`VarunPrasath181`)
**Primary areas:** Real environmental, space-weather, corridor, and cold-chain reference datasets (`data/`), and project demo presentation.
- `data/nasa_power_route.json` — real NASA POWER daily solar irradiance, temperature, humidity, and wind route datasets.
- `data/weather_fallback.json` — Open-Meteo route weather fallback snapshots.
- `data/space_weather_fallback.json` — NOAA SWPC space-weather alert fallback examples.
- `data/cargo_profiles.json` — verified/cited cargo storage limits (WHO, FSSAI, USDA Handbook 66) with honest disclaimers.
- `data/cold_depots.json` — named Tamil Nadu cold-storage facilities with verification status notes.
- `data/reefer_specs.json` — real refrigerated truck body & cooling unit specifications and standards (`d4be65a` / PR #2).
- `data/reefer_telemetry_sample.csv` & `data/reefer_telemetry_metadata.json` — cited 6-record multi-sensor cold-chain temperature excerpt (`arXiv:2103.12895`) with documented limitations (`d4be65a` / PR #2).
- **Project demo presentation (PPT / pitch deck):** in progress as a non-code deliverable for **KAIROS 2027** (not tracked in repository LOC statistics).

### 4. Harish.V (`EMINENCE`)
**Primary areas:** Thermal physics modeling, physics validation hardening, compressor `OFF`-state consistency, and CI compatibility.
- `backend/app/core/simulation/thermal.py` — upgraded exact exponential thermal solver, thermostat modeling, ambient/solar/cargo heat contributions (`e339952` / PR #3).
- `backend/app/core/security/physics_validator.py` — added `temperature_rate` and `frozen_reading` validation checks with uncertainty bounds (`e339952` / PR #3).
- `backend/app/models/sensor.py` — added `CompressorStatus.OFF` enum state (`e339952` / PR #3).
- `OFF`-state pipeline fix across simulation telemetry, holdover estimation, anomaly detection, intelligence engine, and equipment monitoring (`tests/test_compressor_off_telemetry.py`, `95dcc96`).
- `.github/workflows/backend.yml` — SHA-256 repository checkout (`actions/checkout@v7`, `2bf569b`) and Node 24 CI compatibility fix (`3f0e0e7`).
- Diversion speed stabilization, race-condition safeguard in `prime_route_geometry()`, and pinned `Alert.incident_location` hazard markers (`a2f653d`, `71ea387`, `docs/API_CONTRACTS.md`, `backend/tests/test_route_interpolation.py`), plus test-fixture and theme-merge updates (`2875fbf`, `684b9aa`, `9937b60`).
- *Co-authorship note:* Commits `a2f653d` and `2875fbf` (and merge `71ea387`) carry `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>`.

### 5. U. Tushar Karthick (`Fir3TK`)
**Primary areas:** Phase 2 full-stack integration, persistence, initial dashboard, and dependency reproducibility.
- SQLite persistence layer (`backend/app/db/storage.py`), initial `runtime.py` wiring, and Phase 2 route/runtime tests.
- Initial React/Vite/Leaflet dashboard scaffold and Docker/Nginx deployment configs (`deployment/`).
- Reproducible frontend installs (`frontend/package-lock.json`, `npm ci` workflow & Dockerfile updates).
- Repository reorganization and documentation guidance (`docs/PROJECT_STRUCTURE.md`).

---

## Contributor Activity & Code Statistics

`LOC statistics are repository activity measurements and supporting contribution evidence, not definitive legal determinations of authorship or ownership.`

All figures below represent a **historical snapshot** measured at **`HEAD = 9937b60`** (`9937b60e41c2123ef8828c30427b80227291d9c244117548e2b5b25ce31172e2`; committed history at the time of refresh, excluding subsequent or uncommitted changes) and do not necessarily reflect current repository totals. Calculated from `git log --no-merges -M --numstat` using an external local audit script (`compute_loc_stats.py`, **not committed in this repository**).

### Methodology & Exclusions

- **Author email mapping:** Git author display names do not always match GitHub usernames, so commits were mapped by email:
  - `chrisdariusf08@gmail.com` (`Chris`, `RocketBuddyBro`) → **Chris Darius Fredrick (`RocketBuddyBro`)**
  - `mugilansrinivasan08@gmail.com` (`Mugilan Srinivasan`) → **Mugilan S**
  - `m.varun201975@gmail.com` (`VarunPrasath181`; `M. Varun Prasath` on merge PR #2) → **Varun Prasath M (`VarunPrasath181`)**
  - `harish.kae5@gmail.com` (`EMINENCE`) → **Harish.V (`EMINENCE`)**
  - `firetk.fx@gmail.com` (`Fir3TK`) → **U. Tushar Karthick (`Fir3TK`)**
- **Merge commits excluded:** All **24 merge commits** are excluded (`--no-merges`) to prevent double-counting merged diffs.
- **Duplicate commits excluded (via `git patch-id --stable`):** Of 75 non-merge commits, **2 exact duplicate commits** (authored by Mugilan S) were detected and excluded to prevent double-counting:
  - `4e7e3d4` excluded — identical SHA-256 patch-id `585055fd5c1e255a9b75a42ad9cfd164a965ba129aaf8fe3d303c7f9363a69ff` to retained commit `c8f9c4c` (*Build modular cold-chain control room dashboard*, retains `Co-authored-by: Copilot`).
  - `98489e6` excluded — identical SHA-256 patch-id `180828e6312713c9741580ccb1d891b672b550a415e5fb9bd8eb4d1fbc9beb42` to retained commit `8e1e419` (*Refresh dashboard UI and add theme options*, retains `Co-authored-by: Copilot`).
- **`Co-authored-by:` handling:** Five retained commits carry `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>` — three by Mugilan S (`c8f9c4c`, `8e1e419`, `c801ec4`) and two by Harish.V (`a2f653d`, `2875fbf`). Lines are attributed once (no double-counting); AI tooling is not treated as a legal copyright holder.
- **Category separation:** Every file path is assigned to exactly one category:
  - **Primary source code:** application `.py`, `.js`, `.jsx`, `.css`, and launcher scripts (`run.ps1`: 353 lines, `run.cmd`: 6 lines), excluding tests and lockfiles.
  - **Tests:** `backend/tests/*`, `backend/test_api.py`, `frontend/tests/*`, `frontend/src/test/*`, `frontend/playwright.config.js`, `*.test.*`, `*.spec.*`.
  - **Documentation:** `docs/*`, `*.md`, `LICENSE`, `NOTICE`.
  - **Curated datasets & scenarios:** `data/*`, `scenarios/*`.
  - **Config & infrastructure:** `.github/*`, `deployment/*`, `.gitignore`, `*.env.example`, `backend/pyproject.toml`, `backend/requirements.txt`, `frontend/package.json`, `frontend/vite.config.js`, `frontend/index.html`.
- **Excluded files:** `frontend/package-lock.json` (generated lockfile; 2,053 added / 1 deleted / 2,052 net, reported separately for transparency) and **12 historical `.pyc` binary entries** under `backend/app/api/routes/__pycache__/`.
- **Renames, refactors & formatting:** Git rename detection (`-M`) assigns moved files to their destination path. In `90992e4`, `backend/app/core/runtime.py` moved to `backend/app/runtime.py` (`255` pre-rename lines net to `0` against `HEAD`). Refactors, formatting edits, and multi-author overwrites appear as gross additions and deletions rather than sole authorship of the resulting file.
- **Shared files note:** The `Files Changed` value in each `PROJECT TOTAL` row is the **union of unique file paths** across contributors; it is lower than the arithmetic sum of contributor rows when multiple contributors edited the same file.
- **Reconciliation against `HEAD` tree:** `git diff --numstat <empty-tree> 9937b60` (excluding `frontend/package-lock.json`) totals **48,246 lines**. Combined net LOC from the 73 attributed non-merge commits is **48,290 lines** — a residual of **+44 lines** (`99.91%` reconciled), explained by manual merge-conflict resolution edits inside merge commits (including `71ea387`, `63e36af`, and earlier merges; largest deltas: `backend/tests/test_route_interpolation.py`: -65, `frontend/src/utils/hazardMarkers.js`: +50, `frontend/src/utils/hazardMarkers.test.jsx`: +45, `backend/app/core/simulation/engine.py`: +25, `frontend/src/App.jsx`: -9, `frontend/src/components/JourneyProgress.jsx`: -7, `frontend/src/components/ShipmentMap.jsx`: +3, `frontend/src/hooks/useDashboard.js`: +2).

### At a Glance (Net LOC by Category)

| Contributor | Commits | Source | Tests | **Source + Tests** | Docs | Config | Data | **Combined Net** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 44 | 10,566 | 8,430 | **18,996** | 1,624 | 197 | -1 | **20,816** |
| Mugilan S | 16 | 3,621 | 869 | **4,490** | 518 | 25 | 0 | **5,033** |
| Varun Prasath M (`VarunPrasath181`) | 2 | 0 | 0 | **0** | 0 | 0 | 19,798 | **19,798** |
| Harish.V (`EMINENCE`) | 7 | 358 | 348 | **706** | 3 | 0 | 0 | **709** |
| U. Tushar Karthick (`Fir3TK`) | 4 | 846 | 136 | **982** | 658 | 140 | 154 | **1,934** |
| **Project Total (reconciled)** | **73** | **15,391** | **9,783** | **25,174** | **2,803** | **362** | **19,951** | **48,290** |

*(Primary source code excludes unit/E2E tests so application LOC and test LOC remain transparent. See the detailed gross additions/deletions tables below.)*

### Total Code (Primary Source + Tests Combined)

| Contributor | Commits | Files Changed | Lines Added | Lines Deleted | Net LOC |
|---|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 32 | 108 | 19,677 | 681 | 18,996 |
| Mugilan S | 16 | 29 | 5,052 | 562 | 4,490 |
| Varun Prasath M (`VarunPrasath181`) | 0 | 0 | 0 | 0 | 0 |
| Harish.V (`EMINENCE`) | 5 | 21 | 1,034 | 328 | 706 |
| U. Tushar Karthick (`Fir3TK`) | 2 | 15 | 1,094 | 112 | 982 |
| **Project Total (reconciled)** | **55** | **118** | **26,857** | **1,683** | **25,174** |

### Primary Source Code (Application Code & Launcher Scripts)

| Contributor | Commits | Files Changed | Lines Added | Lines Deleted | Net LOC |
|---|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 29 | 70 | 11,119 | 553 | 10,566 |
| Mugilan S | 16 | 21 | 4,160 | 539 | 3,621 |
| Varun Prasath M (`VarunPrasath181`) | 0 | 0 | 0 | 0 | 0 |
| Harish.V (`EMINENCE`) | 3 | 11 | 661 | 303 | 358 |
| U. Tushar Karthick (`Fir3TK`) | 2 | 12 | 957 | 111 | 846 |
| **Project Total (reconciled)** | **50** | **76** | **16,897** | **1,506** | **15,391** |

### Tests (Backend & Frontend Unit / E2E)

| Contributor | Commits | Files Changed | Lines Added | Lines Deleted | Net LOC |
|---|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 23 | 38 | 8,558 | 128 | 8,430 |
| Mugilan S | 11 | 8 | 892 | 23 | 869 |
| Varun Prasath M (`VarunPrasath181`) | 0 | 0 | 0 | 0 | 0 |
| Harish.V (`EMINENCE`) | 4 | 10 | 373 | 25 | 348 |
| U. Tushar Karthick (`Fir3TK`) | 2 | 3 | 137 | 1 | 136 |
| **Project Total (reconciled)** | **40** | **42** | **9,960** | **177** | **9,783** |

### Documentation (`*.md`, `docs/`, `LICENSE`, `NOTICE`)

| Contributor | Commits | Files Changed | Lines Added | Lines Deleted | Net LOC |
|---|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 17 | 28 | 2,759 | 1,135 | 1,624 |
| Mugilan S | 5 | 5 | 540 | 22 | 518 |
| Varun Prasath M (`VarunPrasath181`) | 0 | 0 | 0 | 0 | 0 |
| Harish.V (`EMINENCE`) | 1 | 1 | 4 | 1 | 3 |
| U. Tushar Karthick (`Fir3TK`) | 4 | 22 | 889 | 231 | 658 |
| **Project Total (reconciled)** | **27** | **31** | **4,192** | **1,389** | **2,803** |

*(Note: Chris's documentation count includes `b4febe0`, `fe0bb36`, `4545015`, and the 20 consolidated READMEs removed in `51da54c`.)*

### Curated Datasets & Scenarios (`data/`, `scenarios/`)

| Contributor | Commits | Files Changed | Lines Added | Lines Deleted | Net LOC |
|---|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 2 | 3 | 43 | 44 | -1 |
| Mugilan S | 0 | 0 | 0 | 0 | 0 |
| Varun Prasath M (`VarunPrasath181`) | 2 | 8 | 19,803 | 5 | 19,798 |
| Harish.V (`EMINENCE`) | 0 | 0 | 0 | 0 | 0 |
| U. Tushar Karthick (`Fir3TK`) | 2 | 5 | 154 | 0 | 154 |
| **Project Total (reconciled)** | **6** | **13** | **20,000** | **49** | **19,951** |

*(Note: Large JSON snapshot files inflate raw line counts in `data/`; dataset lines are reported separately from source code so they do not distort application LOC.)*

### Config & Infrastructure (`.github/`, `deployment/`, manifests, `.gitignore`)

| Contributor | Commits | Files Changed | Lines Added | Lines Deleted | Net LOC |
|---|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 5 | 8 | 215 | 18 | 197 |
| Mugilan S | 1 | 4 | 26 | 1 | 25 |
| Varun Prasath M (`VarunPrasath181`) | 0 | 0 | 0 | 0 | 0 |
| Harish.V (`EMINENCE`) | 2 | 1 | 3 | 3 | 0 |
| U. Tushar Karthick (`Fir3TK`) | 2 | 8 | 145 | 5 | 140 |
| **Project Total (reconciled)** | **10** | **13** | **389** | **27** | **362** |

### Combined Total (All Included Categories — Excl. Lockfile, Binaries, Duplicates & Merges)

| Contributor | Commits | Files Changed | Lines Added | Lines Deleted | Net LOC |
|---|---:|---:|---:|---:|---:|
| Chris Darius Fredrick (`RocketBuddyBro`) | 44 | 147 | 22,694 | 1,878 | 20,816 |
| Mugilan S | 16 | 38 | 5,618 | 585 | 5,033 |
| Varun Prasath M (`VarunPrasath181`) | 2 | 8 | 19,803 | 5 | 19,798 |
| Harish.V (`EMINENCE`) | 7 | 23 | 1,041 | 332 | 709 |
| U. Tushar Karthick (`Fir3TK`) | 4 | 50 | 2,282 | 348 | 1,934 |
| **Project Total (reconciled)** | **73** | **175** | **51,438** | **3,148** | **48,290** |

*Excluded generated lockfile (`frontend/package-lock.json`, reference only):* Mugilan S (`c8f9c4c`): +1,068 / -1 (+1,067 net); U. Tushar Karthick (`f06b74a`): +985 / -0 (+985 net); total +2,053 / -1 (+2,052 net).

### Reproducing These Statistics

**Script availability note:** The helper script `compute_loc_stats.py` used to aggregate these tables during the `2026-12-29` and `2026-12-30` audits does **not** exist in this repository or its Git history (no repository path or script commit hash is available). The underlying figures can be reproduced directly against the pinned snapshot commit `9937b60` (`9937b60e41c2123ef8828c30427b80227291d9c244117548e2b5b25ce31172e2`) using the commands below together with the email mappings, exclusions, and category rules documented above:

```bash
SNAPSHOT=9937b60

# 1. Inspect non-merge commit stats with rename detection at the snapshot commit
git log "$SNAPSHOT" --no-merges -M --numstat --format="COMMIT:%H|%an|%ae|%s"

# 2. Verify duplicate commits via stable patch-id
git show c8f9c4c | git patch-id --stable
git show 4e7e3d4 | git patch-id --stable
git show 8e1e419 | git patch-id --stable
git show 98489e6 | git patch-id --stable

# 3. Verify total tracked lines at the snapshot commit against the empty tree
EMPTY_TREE=$(git hash-object -t tree --stdin </dev/null)
git diff --numstat "$EMPTY_TREE" "$SNAPSHOT"
```

LOC totals are **not** measures of code quality or productivity.

---

## Third-Party Attributions

Detailed provenance, units, retrieval timestamps, and limitations for bundled datasets and installed dependencies are documented in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

### External data services

| Service | Official URL | Usage & Data Type | License / Terms |
|---|---|---|---|
| **Open-Meteo** | https://open-meteo.com/ | Live & cached route weather (`weather.py`); historical reanalysis fallback snapshot (`data/weather_fallback.json`) | **Data: CC BY 4.0** (attribution required: *"Weather data from Open-Meteo.com"*). **Free API tier is non-commercial only** (commercial use requires a paid plan). Server source code is AGPLv3 (not bundled in this repo). |
| **NASA POWER** | https://power.larc.nasa.gov/ | Live & cached solar/meteorological data (`satellite.py`); fallback snapshot (`data/nasa_power_route.json`) | Free/open use (public, scientific, educational, commercial). Required acknowledgement: *"The data was obtained from the National Aeronautics and Space Administration (NASA) Langley Research Center (LaRC) Prediction of Worldwide Energy Resource (POWER) Project funded through the NASA Earth Science/Applied Science Program."* Note version/access date for dynamic datasets. |
| **NOAA SWPC** | https://www.swpc.noaa.gov/ | Live & cached space-weather alerts (`space_weather.py`); historical Kp & alert fallback snapshot (`data/space_weather_fallback.json`) | U.S. government works in the **public domain** within the U.S. Attribution requested (*"Data/Image provided by NOAA/NWS Space Weather Prediction Center"*); no implied endorsement or unauthorized logo use; warranty disclaimed. **Verification required** for non-U.S. redistribution or any embedded third-party content in archived PDFs (`prf2563.pdf`). |

### Mapping and routing

| Service / Dataset | Official URL | Role & Data Type | License / Terms |
|---|---|---|---|
| **OSRM** | https://project-osrm.org/ (demo: https://router.project-osrm.org/) | Open-source routing **engine** computing driving routes, distances, durations, and alternatives (live/cached; straight-line haversine fallback when unreachable). **Note:** OSRM is a routing engine, not the owner of OpenStreetMap data. | Engine software: **BSD-2-Clause**. Public demo server (`router.project-osrm.org`) is strictly for reasonable **non-commercial testing/demos** (rate-limited, no SLA, not for production). Self-host for production use. |
| **OpenStreetMap** | https://www.openstreetmap.org/ | Underlying road/map data rendered in the Leaflet dashboard (`© OpenStreetMap contributors`) and routed by OSRM (live tiles) | **ODbL** (Open Database License). Required attribution: `© OpenStreetMap contributors` + `https://www.openstreetmap.org/copyright`. Public `tile.openstreetmap.org` **Tile Usage Policy** requires visible attribution, unique `User-Agent`, valid `Referer`, local caching, and no bulk scraping. *UI check:* `frontend/src/components/ShipmentMap.jsx:183` renders `&copy; OpenStreetMap contributors` (no clickable link to `/copyright` yet). |

### Published guidance and standards

| Source | Official URL / Reference | Data Type in Repo | License / Terms |
|---|---|---|---|
| **WHO Immunization in Practice** | https://iris.who.int/bitstream/handle/10665/193412/9789241549097_eng.pdf | Manually curated reference thresholds in `data/cargo_profiles.json` | **CC BY-NC-SA 3.0 IGO** (Non-Commercial + ShareAlike; commercial use, third-party figures, and WHO logo require permission). **Verification required** for legal review before commercial redistribution if any verbatim text/figures are reproduced alongside Apache 2.0. |
| **FSSAI** | https://fssai.gov.in/upload/advisories/2024/07/669a5e5daca83direction%20merged.pdf | Manually curated dairy/frozen reference thresholds in `data/cargo_profiles.json` | Per `fssai.gov.in` copyright policy: free reproduction permitted accurately and not in a derogatory/misleading context with prominent source acknowledgement; excludes third-party copyrights and FSSAI logos/emblems. |
| **USDA Agricultural Handbook 66** | https://www.ars.usda.gov/ARSUserFiles/oc/np/CommercialStorage/CommercialStorage.pdf | Manually curated fresh-produce reference thresholds in `data/cargo_profiles.json` | U.S. government publication (*Commercial Storage of Fruits, Vegetables, and Florist and Nursery Stocks*, Gross, Wang & Saltveit Eds., 2016 rev. ed.) — generally **U.S. public domain** (17 U.S.C. § 105). **Verification required** for non-U.S. use or third-party figures if reproduced verbatim. |

### Research datasets

| Dataset | Identifiers & URLs | Data Type in Repo | License / Terms |
|---|---|---|---|
| **Cold Chain Strawberry Sensor Dataset** | `NifferLi/cold-chain-strawberry-sensors` · HuggingFace: https://huggingface.co/datasets/NifferLi/cold-chain-strawberry-sensors · Search-matched slug: `NifferLi/Cold-Chain-Transportation-Strawberry` · Paper: [arXiv:2103.12895](https://arxiv.org/abs/2103.12895) (Abdella, Brecht & Uysal, 2021, *Journal of Food Engineering* 298:110477) | 6-record excerpt snapshot (`data/reefer_telemetry_sample.csv`) with metadata (`data/reefer_telemetry_metadata.json`); retrieved `2026-12-28` | **Verification required.** Note (1) slug mismatch between metadata (`cold-chain-strawberry-sensors`) and HuggingFace repository (`Cold-Chain-Transportation-Strawberry`), and (2) no explicit SPDX license metadata was verified on the HuggingFace dataset card. Although `arXiv:2103.12895` is reported as CC BY 4.0, **a paper citation does not by itself establish dataset redistribution rights** for the CSV excerpt. |

### Open-source software (verified against installed manifests)

Verified directly from `backend/venv` (`importlib.metadata`) and `frontend/node_modules/*/package.json`:

| Package | Installed Version | Official URL | Verified License |
|---|---|---|---|
| **FastAPI** | `0.115.6` | https://fastapi.tiangolo.com/ | MIT |
| **Uvicorn** | `0.34.0` | https://www.uvicorn.org/ | BSD-3-Clause |
| **Pydantic** | `2.10.4` | https://docs.pydantic.dev/ | MIT |
| **pydantic-settings** | `2.7.0` | https://docs.pydantic.dev/ | MIT |
| **httpx** | `0.28.1` | https://www.python-httpx.org/ | BSD-3-Clause |
| **python-jose** | `3.3.0` | https://github.com/mpdavis/python-jose | MIT |
| **passlib** | `1.7.4` | https://passlib.readthedocs.io/ | BSD |
| **python-multipart** | `0.0.20` | https://multipart.fastapi.tiangolo.com/ | Apache-2.0 |
| **websockets** | `14.1` | https://websockets.readthedocs.io/ | BSD-3-Clause |
| **pytest** | `8.3.4` | https://docs.pytest.org/ | MIT |
| **pytest-asyncio** | `0.25.0` | https://pytest-asyncio.readthedocs.io/ | Apache-2.0 |
| **React** | `18.3.1` | https://react.dev/ | MIT |
| **react-dom** | `18.3.1` | https://react.dev/ | MIT |
| **Leaflet** | `1.9.4` | https://leafletjs.com/ | BSD-2-Clause |
| **react-leaflet** | `4.2.1` | https://react-leaflet.js.org/ | **`Hippocratic-2.1`** ⚠️ *(non-OSI ethical-source license — **Verification required** for Apache 2.0 compatibility before commercial or restricted redistribution)* |
| **Vite** | `8.4.6` | https://vite.dev/ | MIT |
| **@vitejs/plugin-react** | `6.4.0` | https://github.com/vitejs/vite-plugin-react | MIT |
| **Vitest** | `5.1.2` | https://vitest.dev/ | MIT |
| **Playwright** (`@playwright/test`) | `1.66.1` | https://playwright.dev/ | Apache-2.0 |
| **jsdom** | `31.3.0` | https://github.com/jsdom/jsdom | MIT |
| **@testing-library/react** | `16.3.0` | https://testing-library.com/ | MIT |
| **@testing-library/jest-dom** | `6.6.3` | https://testing-library.com/ | MIT |
| **@testing-library/user-event** | `14.6.1` | https://testing-library.com/ | MIT |

*(Note: `react-leaflet` `4.2.1` uses the Hippocratic License 2.1, which imposes ethical-use restrictions incompatible with standard OSI open-source definitions and Apache 2.0's unrestricted field-of-use model. Review or replace before commercial distribution if Apache 2.0 uniformity is required.)*

---

## Contributor Verification Note

Contribution records in this file should be verified periodically against:

- Git commit history (`git log`, `git shortlog`, `git blame`).
- Pull requests and merge history (including PR #2 and PR #3).
- Co-authored commits (`Co-authored-by:` trailers), where applicable.
- Actual implementation, debugging, and code-review records.

Primary subsystem ownership does **not** automatically establish sole authorship of every line within that subsystem (for example, shared files such as `backend/app/core/simulation/engine.py`, `backend/app/core/security/physics_validator.py`, `frontend/src/App.jsx`, `frontend/src/hooks/useDashboard.js`, and `frontend/src/styles.css` contain commits from multiple contributors).

**Additional history notes:**
- Commit `852f60a` carries a commit message referencing telemetry sequence resumption, but its actual diff touches only `PROJECT_SESSION_REPORT.md`, `frontend/src/App.jsx`, `frontend/src/components/ShipmentMap.jsx`, and `frontend/src/styles.css`. Use commit diffs rather than commit messages alone when verifying authorship.
- Commit `b4febe0` on `origin/main` contains an earlier MIT `LICENSE` draft prior to the Apache 2.0 transition (see the Audit Note under [Repository Licensing & Attribution](#repository-licensing--attribution)).

**Recommended pre-release step:** All five contributors should review and acknowledge their entries in `CREDITS.md` and `NOTICE` before public release or formal legal reliance.

---

## Attribution Record History

| Date | Record | Notes |
|---|---|---|
| `2026-12-29` | Initial comprehensive attribution & LOC audit (`HEAD = b4febe0`) | Recorded all five contributor attributions, reconciled category-separated LOC snapshot (excluding merges, lockfile, `.pyc` binaries, and duplicate commits `4e7e3d4` and `98489e6`), documented third-party data/dependency licenses and unresolved verification items, and clarified separation between `LICENSE`, `NOTICE`, and `CREDITS.md`. |
| `2026-12-29` | Updated LOC snapshot (`HEAD = 5a7da06`) | Refreshed statistics through `5a7da06` (70 attributed non-merge commits, 48,239 combined net LOC, 25,124 source + tests net LOC) and updated `Co-authored-by:` list to include Harish.V's `a2f653d` and `2875fbf`. |
| `2026-12-30` | Updated contributions & LOC snapshot (`HEAD = 9937b60`) | Recorded recent engineering updates from Chris (`9c5517f`, `8fe55f0`, `9da96f9`, `5a7da06`), Mugilan (`369c15e`, `09adba7`, `3570308`, Ocean blue `f44308a`, Sunset `d89c365`), and Harish (`a2f653d`/`71ea387`, `2875fbf`, `684b9aa`/`9937b60`); refreshed LOC snapshot to `9937b60` (73 non-merge commits, 48,290 combined net LOC); added fairness & team-recognition statement. |

---

## Recommended Repository Documentation Structure

Detailed contributor attribution remains in `CREDITS.md`. Current verified repository layout vs. recommended future documents:

```text
LICENSE                      # Present (verbatim official Apache License, Version 2.0)
NOTICE                       # Present (concise Apache 2.0 Section 4(d) notices)
CREDITS.md                   # Present (attribution, stats & audit record)
README.md                    # Present

docs/
├── DATA_SOURCES.md          # Present — detailed data provenance, feeds & dependency licenses
├── ARCHITECTURE.md          # Recommended (not yet created)
├── CONTRIBUTIONS.md         # Recommended (not yet created)
└── SECURITY_MODEL.md        # Recommended (not yet created)
```

*(Existing docs also present under `docs/`: `PROJECT_GUIDE.md`, `PROJECT_STRUCTURE.md`, `API_CONTRACTS.md`, `IMPLEMENTATION_STATUS.md`, `UI_REDESIGN_REPORT.md`, and `demo_script.md`.)*
