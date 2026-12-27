# Backend API Package

This folder contains FastAPI transport code. It should remain thin and delegate
business/runtime operations to `app.runtime`.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `__init__.py` | Marks the API package. | Safe to leave unchanged. |
| `websocket.py` | Maintains shipment, alert, and simulation WebSocket connection sets and broadcasts JSON messages. | Changes affect live frontend delivery. Preserve message `type` and `data` shapes. |

## Subfolders

- `routes/`: HTTP endpoint modules.

## Dependencies

- FastAPI
- Pydantic sensor models
- Python `asyncio` and `json`

## Change rules

- Keep WebSocket message shapes backward-compatible.
- Do not put persistence or simulation logic inside `websocket.py`.
- Handle disconnects and remove stale connections.
- Use `app.runtime` for business operations rather than direct database access.
