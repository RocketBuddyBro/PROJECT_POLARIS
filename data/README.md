# Demo Data

This folder stores repository-level JSON data loaded by the backend.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `demo_shipments.json` | Seed shipment, route, status, and holdover data. | Keep IDs and field names aligned with Pydantic models and frontend assumptions. |
| `cargo_profiles.json` | Reference temperature bands for vaccine, produce, and frozen cargo. | Domain data; changes affect demo risk thresholds and should be reviewed by the team. |

## Dependencies

- No runtime package dependencies
- Loaded by `app.runtime` and used by the demo flow

## Change rules

- Valid JSON only.
- Preserve Celsius units and seconds for excursion time.
- Do not add secrets or personal data.
- Changes to seed shipment IDs require test and frontend updates.
