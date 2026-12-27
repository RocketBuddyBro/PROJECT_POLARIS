# POLARIS Frontend

The frontend is a React 18 + Vite dashboard with a Leaflet route map and live
WebSocket telemetry panels.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `Dockerfile` | Builds the dashboard and serves it with Nginx. | Keep the build/output paths aligned with `vite.config.js` and `nginx.conf`. |
| `index.html` | Vite HTML entry point. | Safe for page metadata; preserve the `root` element. |
| `package.json` | npm scripts and exact frontend dependencies. | Update lockfile and CI when dependencies change. |
| `vite.config.js` | React plugin and development proxies for `/api` and `/ws`. | Preserve proxy paths unless backend routing changes. |
| `src/` | React components, entrypoint, and styles. | See `src/README.md`. |

## Dependencies

- React and React DOM 18
- React Leaflet and Leaflet 1.9
- Vite 5 and `@vitejs/plugin-react`
- Browser APIs: Fetch, WebSocket, and `window.location`

## Change rules

- Keep API and WebSocket URLs configurable through Vite environment variables.
- Preserve the `/api` and `/ws` proxy paths used by local development.
- Do not commit `node_modules/` or `dist/`.
- Run `npm ci` and `npm run build` for a reproducible install and validation.
