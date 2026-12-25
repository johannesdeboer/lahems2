---
id: T-052
title: "Localize remaining setup and entity labels"
executor: codex
size: M
phase: 2
status: review
shape: ship
depends_on: [T-038]
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/const.py, custom_components/lahems2/translations/en.json, tests/test_config_flow.py, docs/CONTEXT.md, CHANGELOG.md, custom_components/lahems2/sensor.py, tests/test_milestone.py]
new_files: []
context: [Config flow, Snapshot coordinator and sensors]
attempts: 0
---
## Goal

Replace literal config choices and fixed entity labels with Home Assistant translation keys. Preserve user names and existing saved values.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Test translated phase options including the unset value and representative input mirror names. Retain entity unique IDs. Audit remaining fixed labels in config_flow.py and sensor.py.

## Context

See reports/T-034.md and the Config flow, Snapshot coordinator and sensors section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
- 2026-12-24: Localized setup choices, previews, mirror and device names while preserving saved values and IDs. Both full runs passed (161 tests).
