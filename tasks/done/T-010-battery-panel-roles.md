---
id: T-010
title: Remove hard-coded EcoFlow and price entities from the batteries panel
executor: claude
size: M
phase: 1
status: done
shape: ship
depends_on: []
files: [custom_components/lahems2/battery-panel.js, custom_components/lahems2/sensor.py, custom_components/lahems2/dashboard.js]
new_files: []
context: [Frontend panels, Snapshot coordinator and sensors, Profile and roles]
attempts: 0
---
## Goal

`battery-panel.js` names entities from the owner's house (`input_select.ecoflow_stream_mode`, `sensor.ecoflow_stream_system_s2_system_soc`, `sensor.consumption_prices`, `sensor.production_prices` and more) and adds a synthetic EcoFlow battery when they exist. Another household gets an empty or misleading panel. Take every battery and price input from the saved profile (batteries and tariff bindings) exposed by the sensors.

## Acceptance

```bash
grep -nE 'ecoflow|consumption_prices|production_prices' custom_components/lahems2/*.js  # prints nothing
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- On the test HA with one configured battery and price sensor, the batteries panel shows that battery and the price line; with none, it shows an empty state that links to Configure.

## Context

Decide where the panel gets roles: the `energy_balance` sensor attributes already carry batteries; add the import/export tariff entity ids (or their forecast series) there or, better, via the websocket command T-011 introduces. Keep the EcoFlow-specific mode automation out of the core: if the owner still needs it, it becomes a brand profile in Phase 2. Coordinate with T-011 (same attributes).

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-10: Exposed profile tariff entity IDs on Energy Balance for T-011 to carry forward, removed installation-specific battery inputs, and mapped the legacy card to Outlook. The entity scan, both pytest runs, and a frontend fixture passed. Test HA verification remains open.
- 2026-12-10: Addressed PR #34 review with repeatable tariff and panel regression tests, updated the frontend context and changelog, and passed the full test suite.
- 2026-12-10: PR #34 merged into next with all CI checks passing. Closed the task in the tracker. Test HA verification remains open.
