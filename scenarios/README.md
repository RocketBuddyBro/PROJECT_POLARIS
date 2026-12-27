# Demo Scenarios

This folder stores declarative disruption scenarios used by the simulation API.

## Files

| File | Purpose | Change safety |
|---|---|---|
| `demo_scenarios.json` | Scenario IDs, labels, descriptions, types, durations, and engine effects. | Contract-sensitive. Keep IDs aligned with frontend buttons and API tests. |

## Dependencies

- Loaded by `app/api/routes/simulation.py`
- Effects are consumed by `app/core/simulation/engine.py`

## Change rules

- Use supported effect keys: `compressor_status`, `door_state`,
  `ambient_temp`, `tamper`, and `signal_loss`.
- Keep durations in seconds.
- Do not add unsupported effect keys without updating the engine.
- Preserve scenario IDs unless all consumers are migrated.
