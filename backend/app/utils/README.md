# Utility Placeholder

This folder is reserved for cross-cutting helpers that are not domain models,
routes, or persistence.

## Current files

- `__init__.py`: package marker only.

## Dependencies

- None currently.

## Change rules

- Add helpers here only when two or more modules need the same behavior.
- Avoid generic "misc" modules; prefer focused utility names.
- Do not hide domain rules or error handling in utilities.
