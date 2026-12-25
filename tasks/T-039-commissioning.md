---
id: T-039
title: "Gate battery control on commissioning"
executor: claude
size: M
phase: 2
status: backlog
shape: ship
depends_on: [T-035, T-047]
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/const.py, custom_components/lahems2/translations/en.json, tests/test_config_flow.py, docs/CONTEXT.md, CHANGELOG.md, custom_components/lahems2/battery_control.py, custom_components/lahems2/fleet_dispatch.py, custom_components/lahems2/fleet_test.py, custom_components/lahems2/__init__.py, tests/test_live_mode_safety.py, docs/USER-GUIDE.md]
new_files: [custom_components/lahems2/commissioning.py, tests/test_commissioning.py]
context: [Battery commands and Live Mode, Config flow]
only: claude
attempts: 0
---
## Goal

Require a recorded per-battery readiness check before enabling Live control. Keep the assessment read-only in Shadow.
Stationary batteries only: the EV charger stays under V2G Liberty and is never commissioned for LAHEMS2 control.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Test missing or stale power and SoC, sign, limits, controller ownership, remapping and restart. Block unverified devices on both command paths. Preserve confirmation, admin, lock, lease and fleet request checks. Document migration and owner hardware validation.

## Context

See reports/T-034.md and the Battery commands and Live Mode, Config flow section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
