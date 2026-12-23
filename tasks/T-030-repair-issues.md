---
id: T-030
title: Add repair issues for stale Live Mode inputs and removed entities
executor: claude
size: M
phase: 2
status: review
shape: ship
depends_on: [T-031]
files: [custom_components/lahems2/coordinator.py, custom_components/lahems2/__init__.py, custom_components/lahems2/translations/en.json, tests/, docs/CONTEXT.md, CHANGELOG.md]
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

The snapshot and stale-input logic moved to coordinator.py in T-023; raise and clear issues there. No discovery design task exists yet, so link removed-entity repairs to the options flow for now; a later setup health page can change the link. Shadow Mode stays read-only: a repair only reports, it never changes Live Mode.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: Phase 1 review (T-027): ready after T-031. Pointed it at coordinator.py (sensor.py no longer builds the snapshot) and dropped the wait for a discovery design that has no task (claude).
- 2026-12-23: Added reporting and recovery for stale required Live Mode inputs, missing Recorder and missing or removed bindings. All 155 tests passed (codex).
