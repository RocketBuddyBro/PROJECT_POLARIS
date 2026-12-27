# GitHub Actions Workflow

This folder contains continuous validation for the backend and frontend.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `backend.yml` | Uses Python 3.12 and Node 20, installs dependencies, runs backend tests, and builds the dashboard. | Update only when required validation commands or supported runtimes change. |

## Dependencies

- GitHub Actions
- `actions/checkout`
- `actions/setup-python`
- `actions/setup-node`
- Backend `requirements.txt`
- Frontend `package.json`

## Change rules

- Keep CI aligned with local validation commands.
- Prefer `npm ci` only after a committed `package-lock.json` exists.
- Do not add secrets to workflow YAML.
- Do not disable tests or build checks to make CI pass.
