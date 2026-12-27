# Deployment Files

This folder contains the local container deployment for the backend and
frontend.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `backend.Dockerfile` | Builds the Python backend image and copies required data/scenarios. | Preserve `/app/app`, `/app/data`, `/app/scenarios`, and runtime database path. |
| `docker-compose.yml` | Runs backend and frontend with a persistent volume. | Changes affect local deployment and port mapping. |
| `nginx.conf` | Serves the frontend and proxies `/api` and `/ws` to the backend. | Preserve WebSocket upgrade headers and backend service name. |

## Dependencies

- Docker and Docker Compose
- Python 3.12 backend requirements
- Node/Vite frontend build
- Nginx image used by `frontend/Dockerfile`

## Change rules

- Keep `DATABASE_URL` pointed to the mounted runtime volume.
- Do not bake secrets into Dockerfiles or Compose files.
- Test `docker compose config` and a local compose startup after edits.
- Deployment here is a demo/local setup, not production AWS infrastructure.
