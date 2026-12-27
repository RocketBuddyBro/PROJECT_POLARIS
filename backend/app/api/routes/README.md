# HTTP Route Modules

Each module defines a focused FastAPI router. Routes receive shared runtime
state through `request.app.state.runtime`.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `__init__.py` | Exports route modules for `main.py`. | Update when adding/removing a route module. |
| `health.py` | Returns service health and version. | Safe to extend with non-secret diagnostics. |
| `shipments.py` | Lists, creates, retrieves, and returns history for shipments. | Preserve URL paths and response models. |
| `simulation.py` | Lists scenarios and starts/stops/triggers simulations. | Scenario IDs and JSON effects are demo contracts. |
| `alerts.py` | Lists alerts and acknowledges them. | Preserve alert IDs and acknowledgment response shape. |
| `audit.py` | Lists audit entries and verifies chain integrity. | Verification semantics must stay consistent with `RuntimeState`. |

## Dependencies

- FastAPI `APIRouter`, `Request`, and `HTTPException`
- Pydantic models in `app/models`
- Shared runtime from `app.runtime`
- Scenario JSON from the repository-level `scenarios/` folder

## Change rules

- Keep route parameters and response models compatible with the frontend.
- Convert expected domain failures into explicit HTTP errors.
- Do not perform database writes directly in route modules.
- When changing a route contract, update frontend code and route tests together.
