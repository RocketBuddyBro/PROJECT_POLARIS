# Database Package

This folder contains the current SQLite repository used by the demo runtime.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `__init__.py` | Marks the database package. | Safe to leave unchanged. |
| `storage.py` | Creates tables and persists shipments, readings, alerts, and audit entries. | High-impact persistence code. Preserve table/data contracts and test migrations. |

## Dependencies

- Python standard library `sqlite3`, `json`, and `pathlib`
- No third-party database package

## Change rules

- Keep database URLs restricted to supported SQLite forms.
- Preserve serialized JSON field names because runtime models deserialize them.
- Add schema migrations before changing table structure.
- Do not place FastAPI or WebSocket logic in this folder.
