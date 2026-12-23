---
id: T-031
title: Group hass.data keys under one typed object
executor: claude
size: S
phase: 2
status: review
shape: ship
depends_on: [T-022]
files: [custom_components/lahems2/battery_control.py, custom_components/lahems2/fleet_dispatch.py, custom_components/lahems2/meter_review.py, custom_components/lahems2/const.py, custom_components/lahems2/coordinator.py, tests/, docs/CONTEXT.md]
new_files: []
context: [Battery commands and Live Mode]
attempts: 0
---
## Goal

Four loose `hass.data` keys: `FLEET_LEASE` (const.py), `PENDING_NOM` (battery_control.py), the battery mode lock (`f"{DOMAIN}_battery_mode_lock"` in battery_control.py and `COMMAND_LOCK` in fleet_dispatch.py, the same string twice) and `lahems2_meter_reviews` (meter_review.py). coordinator.py reads the lease. Group them in one dataclass under a `HassKey` so the Live Mode state is in one place.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Touches Live Mode code: claude only. T-022 landed: keep `async_restore_lease` and the per-entry lease Store working, and keep one lock object shared by both command paths.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: Phase 1 review (T-027): ready; first in Phase 2. Files now include coordinator.py, tests/ and docs/CONTEXT.md; Phase 1 escalations came from missing test and doc paths (claude).

- 2026-12-23: Grouped the four runtime keys, verified both command paths share one lock, and passed all 156 tests (codex).
