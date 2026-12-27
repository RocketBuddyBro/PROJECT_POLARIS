# External Integration Placeholder

This folder is reserved for adapters to external services such as Open-Meteo,
NASA POWER, NOAA SWPC, and routing providers.

## Current files

- `__init__.py`: package marker only.

## Dependencies

- None currently.
- Future adapters should use `httpx` or the existing HTTP client dependency.

## Change rules

- Keep provider-specific parsing and error handling inside adapter modules.
- Do not make API calls directly from route handlers.
- Add caching and explicit timeout/fallback behavior before enabling live
  providers.
