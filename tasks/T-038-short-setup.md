---
id: T-038
title: "Allow Shadow setup with just a battery and a price sensor"
executor: claude
size: M
phase: 2
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/const.py, custom_components/lahems2/translations/en.json, tests/test_config_flow.py, docs/CONTEXT.md, CHANGELOG.md, custom_components/lahems2/inputs.py, custom_components/lahems2/model.py, custom_components/lahems2/coordinator.py, custom_components/lahems2/sensor.py, scripts/test_run.py, tests/test_milestone.py, docs/USER-GUIDE.md]
new_files: []
context: [Config flow, Inputs and readings]
only: claude
attempts: 0
---
## Goal

Make heating and grid inputs optional on a short setup path. Keep advanced configuration and existing entries intact.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Test a fresh entry with battery power, SoC and import price only. Load in Shadow, show unavailable dependent plans without fabricating readings and retain Live safeguards. Exercise this fixture in scripts/test_run.py alongside the original. Record fewer than six screens and a timed human run under five minutes.

## Context

See reports/T-034.md and the Config flow, Inputs and readings section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
