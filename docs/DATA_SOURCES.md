# PROJECT POLARIS — Data Sources, Provenance & Licensing

This document records the provenance, data classification, retrieval dates, installed dependency licenses, and verification status of datasets, external feeds, and third-party software used by **PROJECT POLARIS**.

## Data Classification Key

| Classification | Meaning |
|---|---|
| **Live** | Fetched from a remote API at runtime with explicit timeouts. |
| **Cached** | Live API response held temporarily in `ExternalAPICache` with TTL (`600 s` weather, `300 s` routing, `3600 s` satellite/space weather). |
| **Fallback snapshot** | Historical/sample data stored in `data/` for offline reference or fallback demos (not live telemetry). |
| **Derived** | Computed mathematically from published inputs or simulated models (e.g., thermal projection, surface-area approximation, route deltas). |
| **Manually curated** | Thresholds, facility lists, or demo seed records compiled from cited sources with documented assumptions. |

---

## Bundled Files in `data/`

| File | Classification | Source(s) | Retrieved / Notes | License / Terms |
|---|---|---|---|---|
| `data/nasa_power_route.json` | Fallback snapshot | NASA POWER daily point API (`https://power.larc.nasa.gov/api/temporal/daily/point`) — `ALLSKY_SFC_SW_DWN`, `T2M`, `RH2M`, `WS10M` | `2026-12-28T07:12:57Z`; Chennai–Bengaluru and route waypoints | Free/open use. Required acknowledgement: *"The data was obtained from the National Aeronautics and Space Administration (NASA) Langley Research Center (LaRC) Prediction of Worldwide Energy Resource (POWER) Project funded through the NASA Earth Science/Applied Science Program."* |
| `data/weather_fallback.json` | Fallback snapshot | Open-Meteo Historical Weather API (`https://archive-api.open-meteo.com/v1/archive`) — historical reanalysis (`Asia/Kolkata`) | `2026-12-28T07:26:52Z`; units: `°C`, `m/s`, `mm` | **CC BY 4.0** (attribution: *"Weather data from Open-Meteo.com"*). Free API tier is **non-commercial only**. Server source is AGPLv3 (not bundled). |
| `data/space_weather_fallback.json` | Fallback snapshot | NOAA SWPC 2024 Q4 Daily Geomagnetic Data (`https://www.ngdc.noaa.gov/stp/space-weather/swpc-products/annual_reports/daily_solar_indices_summaries/daily_geomagnetic_data/2024Q4_DGD.txt`) & Weekly Report 2563 (`.../2024/10/prf2563.pdf`) | `2026-12-28`; historical planetary Kp and geomagnetic alerts | U.S. government works in **public domain** within the U.S.; attribution requested; no implied endorsement/logo use. **Verification required** for non-U.S. redistribution or third-party content inside `prf2563.pdf`. |
| `data/cargo_profiles.json` | Manually curated (with derived simulation assumptions) | WHO Immunization in Practice (`https://iris.who.int/bitstream/handle/10665/193412/9789241549097_eng.pdf`), FSSAI (`https://fssai.gov.in/upload/advisories/2024/07/669a5e5daca83direction%20merged.pdf`), USDA Handbook 66 (`https://www.ars.usda.gov/ARSUserFiles/oc/np/CommercialStorage/CommercialStorage.pdf`) | Excursion budgets and select bounds are prototype assumptions noted in `data_notes` | **WHO:** CC BY-NC-SA 3.0 IGO (non-commercial/ShareAlike; **Verification required** if verbatim text/figures reused with Apache 2.0). **FSSAI:** free accurate reproduction with source acknowledgement, excl. third-party content & logos. **USDA Handbook 66:** generally U.S. public domain (17 U.S.C. § 105; **Verification required** for non-U.S./third-party elements). |
| `data/cold_depots.json` | Manually curated | Published business websites listed per facility | `2026-12-28`; `latitude`/`longitude` are `null` (`coordinate_status: "unverified"`) | Verification required |
| `data/reefer_specs.json` | Manually curated + derived geometry | Tata Motors ILCV/SFC 407 leaflets, Carrier Transicold Vector 1550, Thermo King SLXi (URLs inside file metadata) | `2026-12-28`; published values separated from calculated rectangular-prism areas; ATP K-values are regulatory limits, not measured U-values | Verification required |
| `data/reefer_telemetry_sample.csv` & `data/reefer_telemetry_metadata.json` | Fallback snapshot (research excerpt) | `NifferLi/cold-chain-strawberry-sensors` ([HuggingFace](https://huggingface.co/datasets/NifferLi/cold-chain-strawberry-sensors), search-matched slug `NifferLi/Cold-Chain-Transportation-Strawberry`, [arXiv:2103.12895](https://arxiv.org/abs/2103.12895)) | `2026-12-28`; 6 consecutive records (`2019-03-12 12:30`–`13:20`, 10-min intervals, temperature only; blanks = null) | **Verification required.** Dataset card slug mismatch noted; no explicit SPDX tag verified on HuggingFace card. Do **not** treat the `arXiv:2103.12895` citation (reported CC BY 4.0) as standalone proof of redistribution rights for the CSV excerpt. |
| `data/demo_shipments.json` & `data/demo_shipments_extra.json` | Manually curated (demo seed) | Internal POLARIS demo scenarios (`VAC-CHN-BLR-001`, `PRD-MUM-DEL-002`) | Built-in corridor depot fallback coordinates used for Plan B diversion are explicitly tagged `coordinate_status: "approximate"` | Apache-2.0 (original POLARIS seed config) |

---

## Live / Cached Runtime Feeds

| Feed | Classification | Endpoint | Cache TTL | Offline Fallback | Terms & Usage Policy |
|---|---|---|---|---|---|
| **Open-Meteo** | Live / Cached | `https://api.open-meteo.com/v1/forecast` | `600 s` | Stale cache / `fallback` provenance | CC BY 4.0 data; attribution required (*"Weather data from Open-Meteo.com"*). Free API tier is **non-commercial only** (paid plan required for commercial deployments). |
| **NASA POWER** | Live / Cached | `https://power.larc.nasa.gov/api/temporal/daily/point` | `3600 s` | Stale cache / skipped | Free/open use; include NASA LaRC POWER acknowledgement text; note access date/version for dynamic datasets. |
| **NOAA SWPC** | Live / Cached | `https://services.swpc.noaa.gov/products/alerts.json` | `3600 s` | Stale cache / skipped | U.S. public domain; attribute NOAA/NWS SWPC; no warranty or implied endorsement. |
| **OSRM** | Live / Cached | `https://router.project-osrm.org/route/v1/driving/` | `300 s` | Straight-line haversine route (`source: "fallback"`) | Engine is **BSD-2-Clause**. Public demo server is strictly non-production/testing, rate-limited, no SLA; self-host for production. |
| **OpenStreetMap tiles** | Live | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` (optional CARTO via `VITE_CARTO_API_KEY`) | Browser cache | Attribution required: `© OpenStreetMap contributors` | **ODbL** (`https://www.openstreetmap.org/copyright`). Public Tile Usage Policy requires visible attribution, unique `User-Agent`, valid `Referer`, local caching, and no bulk scraping. |

**OSRM vs. OpenStreetMap:** OSRM is an open-source routing engine that computes routes over OpenStreetMap data. OSRM does **not** own OpenStreetMap data.

**Frontend attribution check:** `frontend/src/components/ShipmentMap.jsx:183` renders `attribution="&copy; OpenStreetMap contributors"`. Adding a clickable anchor link to `https://www.openstreetmap.org/copyright` and an Open-Meteo CC BY 4.0 credit in the UI is recommended prior to public commercial deployment.

---

## Installed Software Dependency Licenses

Verified directly from `backend/venv` (`importlib.metadata`) and `frontend/node_modules/*/package.json`:

| Ecosystem | Package | Version | License |
|---|---|---|---|
| Python | `fastapi` | `0.115.6` | MIT |
| Python | `uvicorn` | `0.34.0` | BSD-3-Clause |
| Python | `pydantic` | `2.10.4` | MIT |
| Python | `pydantic-settings` | `2.7.0` | MIT |
| Python | `httpx` | `0.28.1` | BSD-3-Clause |
| Python | `python-jose` | `3.3.0` | MIT |
| Python | `passlib` | `1.7.4` | BSD |
| Python | `python-multipart` | `0.0.20` | Apache-2.0 |
| Python | `websockets` | `14.1` | BSD-3-Clause |
| Python | `pytest` | `8.3.4` | MIT |
| Python | `pytest-asyncio` | `0.25.0` | Apache-2.0 |
| Node | `react` | `18.3.1` | MIT |
| Node | `react-dom` | `18.3.1` | MIT |
| Node | `leaflet` | `1.9.4` | BSD-2-Clause |
| Node | **`react-leaflet`** | **`4.2.1`** | **`Hippocratic-2.1`** ⚠️ *(non-OSI ethical-source license — **Verification required** for Apache 2.0 compatibility)* |
| Node | `vite` | `8.4.6` | MIT |
| Node | `@vitejs/plugin-react` | `6.4.0` | MIT |
| Node | `vitest` | `5.1.2` | MIT |
| Node | `@playwright/test` | `1.66.1` | Apache-2.0 |
| Node | `jsdom` | `31.3.0` | MIT |
| Node | `@testing-library/react` | `16.3.0` | MIT |
| Node | `@testing-library/jest-dom` | `6.6.3` | MIT |
| Node | `@testing-library/user-event` | `14.6.1` | MIT |

---

## Verification Status

All items marked `Verification required` — notably **`react-leaflet` (`Hippocratic-2.1`)**, **Open-Meteo's free-tier non-commercial limit**, **WHO CC BY-NC-SA 3.0 IGO** compatibility for verbatim excerpts, and the **HuggingFace strawberry dataset card license / slug mismatch** — should be confirmed directly from upstream terms prior to commercial use or formal redistribution.
