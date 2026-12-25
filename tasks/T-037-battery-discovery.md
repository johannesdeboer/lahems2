---
id: T-037
title: "Suggest battery bindings from registered devices"
executor: codex
size: M
phase: 2
status: review
shape: ship
depends_on: [T-036, T-038]
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/const.py, custom_components/lahems2/translations/en.json, tests/test_config_flow.py, docs/CONTEXT.md, CHANGELOG.md, custom_components/lahems2/sources.py, tests/test_sources.py]
new_files: []
context: [Inputs and readings, Config flow]
attempts: 0
---
## Goal

Extend sources.device_defaults and battery_defaults with profile matching. Show suggestions for confirmation and allow corrections.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Registry tests cover a match, competing candidates, missing metadata and manual overrides. Keep storage identities separate and leave controls disabled.

## Context

See reports/T-034.md and the Inputs and readings, Config flow section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
- 2026-12-24: Added editable profile suggestions and storage isolation using the T-036 cache contract. Both full runs passed (161 tests). Brand YAML was unavailable, so registry tests use synthetic profiles.
