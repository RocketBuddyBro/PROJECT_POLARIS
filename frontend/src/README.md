# Frontend Source

This folder contains the dashboard source code and styles.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `main.jsx` | Mounts React, imports Leaflet CSS, and enables Strict Mode. | Preserve the `root` element and global CSS imports. |
| `App.jsx` | Loads shipments, opens telemetry WebSockets, renders the Leaflet route, triggers scenarios, and displays alerts/audit status. | High-impact UI and API contract file. Update route tests/manual checks together. |
| `styles.css` | Dashboard layout, map, cards, controls, and responsive behavior. | Safe for visual changes; preserve essential map height and mobile layout. |

## Dependencies

- React hooks
- React Leaflet components
- Leaflet icon API
- Backend `/api` and `/ws` endpoints

## Change rules

- Preserve JSON field names returned by the backend.
- Use `VITE_API_BASE_URL` and `VITE_WS_BASE_URL` when configured.
- Handle loading and connection failures explicitly.
- Keep scenario IDs aligned with `scenarios/demo_scenarios.json`.
