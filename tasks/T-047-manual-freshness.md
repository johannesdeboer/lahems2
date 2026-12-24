---
id: T-047
title: "Verify freshness before manual mode changes"
executor: claude
size: M
phase: 2
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/battery_control.py, custom_components/lahems2/inputs.py, tests/test_live_mode_safety.py, docs/USER-GUIDE.md, docs/CONTEXT.md, CHANGELOG.md]
new_files: []
context: [Battery commands and Live Mode]
only: claude
attempts: 0
---
## Goal

Close the gap between a current select option and current battery telemetry in battery_control.py.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Test stale and missing power or SoC with an available controller. Reject unsafe requests before the service call and prove fresh authorized commands still work. Cover both select types and retain shared lock, lease and fleet checks. Document safe fallback behavior.

## Context

See reports/T-034.md and the Battery commands and Live Mode section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
