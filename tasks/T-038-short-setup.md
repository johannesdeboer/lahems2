---
id: T-038
title: "Allow Shadow setup with just a battery and a price sensor"
executor: claude
size: M
phase: 2
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/const.py, custom_components/lahems2/translations/en.json, tests/test_config_flow.py, docs/CONTEXT.md, CHANGELOG.md, custom_components/lahems2/inputs.py, custom_components/lahems2/model.py, custom_components/lahems2/coordinator.py, custom_components/lahems2/sensor.py, scripts/test_run.py, tests/test_milestone.py, docs/USER-GUIDE.md, README.md, custom_components/lahems2/dashboard.js]
new_files: []
context: [Config flow, Inputs and readings]
only: claude
attempts: 0
---
## Goal

Make heating and grid inputs optional on a short setup path. Keep advanced configuration and existing entries intact.

The Phase 2 gate in README.md is a fresh install with one battery and a price sensor, set up in
under 6 steps. Today `const.py` marks the indoor temperature, the heat pump thermostat and the grid
meter `required=True`, and setup shows six forms (area, temperatures, heat, energy, battery,
review), so that home cannot finish setup at all.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Test a fresh entry with battery power, SoC and import price only. Load in Shadow, show unavailable dependent plans without fabricating readings and retain Live safeguards. Exercise this fixture in scripts/test_run.py alongside the original. Record the number of setup screens for the short path in the Log: it must be fewer than six. The timed human run under five minutes is the owner's gate check, not part of this task.

## Context

See finding 3 in reports/T-034.md and the Config flow, Inputs and readings sections of docs/CONTEXT.md.

- Live Mode still needs a fresh grid meter (`battery_coordination._live_block`). A home without one
  stays in Shadow: block or hide the Live option and say why, don't loosen the check.
- Without heating inputs the heating advice and room forecast must show as unavailable, not zero.
  Fix `dashboard.js` only where the overview would otherwise break or show invented values.
- Update "What you need" in README.md and the setup steps in docs/USER-GUIDE.md.
- Saved entries must load unchanged; if the stored profile shape changes, that is a migration and
  needs a test like the version 2 one in tests/test_live_mode_safety.py.

## Log

- 2026-12-24: Drafted in T-034.
- 2026-12-24 (claude): Added a short setup path: "Set up heating" off on the first screen skips temperatures and heat, makes the grid meter optional and goes energy → battery → review. **Short path: 4 setup screens** (area, energy, battery, review), against 6 before. Live Mode is refused without a grid meter (`live_mode_needs_grid_meter`); `_live_block` unchanged. Heating advice, room forecast and battery plans show waiting/hold states, with no readings filled in. Stored profile shape unchanged, so no migration. scripts/test_run.py now runs the short fixture after the original one; on a real HA, both setups load (4 steps for the short one), but the panel checks time out in this sandbox, before and after the change. Full suite: 161 passed.
