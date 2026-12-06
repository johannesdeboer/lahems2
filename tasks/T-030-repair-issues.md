---
id: T-030
title: Add repair issues for stale Live Mode inputs and removed entities
executor: claude
size: M
phase: 2
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/sensor.py, custom_components/lahems2/translations/en.json]
new_files: []
context: [Snapshot coordinator and sensors, Battery commands and Live Mode]
attempts: 0
---
## Goal

Gold rule repair-issues: raise an HA repair when Live Mode is on while required inputs are stale, when Recorder is missing, or when a bound entity was removed; clear it when fixed.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- Tests create and clear each issue via `homeassistant.helpers.issue_registry`.

## Context

Wait for the Phase 2 discovery design; removed-entity repairs may link to the new setup health page.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
