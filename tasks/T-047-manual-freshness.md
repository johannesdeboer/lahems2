---
id: T-047
title: "Verify freshness before manual mode changes"
executor: claude
size: M
phase: 2
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/battery_control.py, custom_components/lahems2/battery_coordination.py, custom_components/lahems2/const.py, custom_components/lahems2/inputs.py, tests/test_live_mode_safety.py, docs/USER-GUIDE.md, docs/CONTEXT.md, CHANGELOG.md]
new_files: []
context: [Battery commands and Live Mode]
only: claude
attempts: 0
---
## Goal

Close the gap between a current select option and current battery telemetry in battery_control.py.

Today `websocket_battery_mode` checks Live Mode, admin, the shared lock, the fleet lease and that
the mode select offers the option, but never checks that the battery's measured power and state of
charge are recent. A select that still answers can outlive its telemetry, so a mode is sent to a
battery whose state LAHEMS2 no longer knows. After this task a manual mode change is refused when
either reading is missing, unavailable or older than the limit, and the panel shows why.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Test stale and missing power or SoC with an available controller. Reject unsafe requests before the service call and prove fresh authorized commands still work. Cover both select types and retain shared lock, lease and fleet checks. Document safe fallback behavior.

## Context

See finding 1 in reports/T-034.md and the Battery commands and Live Mode section of docs/CONTEXT.md.

- Put the check in `battery_controls(hass, batteries)` as a control `reason`, so the panel greys
  the buttons and `websocket_battery_mode` refuses through its existing `mode["reason"]` branch
  before `select_option`. Read the two readings from the battery's `bindings` (`battery_power`,
  `battery_soc`) with `_bound_entity`, and age them with `State.last_reported`.
- Use the same limit as the dispatch preview: `battery_coordination._live_block` uses
  `_fresh(..., timedelta(minutes=2))` for battery power and SoC. Share one constant or helper
  (in `const.py` or `battery_coordination.py`) instead of a second hard-coded 2 minutes.
- "Both select types" means `select` and `input_select` controllers (the latter also needs its
  guard automation on). Keep the reason texts in the existing English style of this file.
- The EV is out of scope: V2G Liberty owns the charger (docs/energy-planning-roadmap.md).

## Log

- 2026-12-24: Drafted in T-034.
- 2026-12-24: claude: battery_controls refuses manual modes without fresh power and SoC (shared BATTERY_READING_MAX_AGE); 14 new tests in test_live_mode_safety.py, fixture fix in test_milestone.py; full suite 173 passed.
