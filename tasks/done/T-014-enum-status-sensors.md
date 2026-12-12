---
id: T-014
title: Make status sensors ENUM with translated states
executor: local
size: M
phase: 1
status: review
shape: ship
depends_on: [T-011]
files: [custom_components/lahems2/sensor.py, custom_components/lahems2/translations/en.json, tests/test_milestone.py, docs/CONTEXT.md, CHANGELOG.md]
new_files: []
context: [Snapshot coordinator and sensors, Frontend panels]
attempts: 0
---
## Goal

Status sensors return English strings ("Ready", "Check inputs", "Monitoring", "Standby"). Use `SensorDeviceClass.ENUM` with `options` (lowercase snake_case keys) and translated states, and use sentence-case entity names ("Data status").

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- Every ENUM sensor's `options` matches the keys under `entity.sensor.<key>.state` in en.json (add a test).

## Context

Changing the state values is a breaking change for automations and for the panels, which compare strings. Grep the JS files for each old string and update them in the same PR (add those JS files to `files` before starting). Entity ids do not change for existing installs. Start after T-011 lands, since both touch sensor.py.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-10: Completed the three existing ENUM conversions with translated P1 input failure states and option/translation parity coverage. The panel search found no consumers of the changed state values. The acceptance and fail-fast runs each passed 72 tests and 5 subtests.
- 2026-12-10: Verified each ENUM sensor's translation keys individually and added Home Assistant state assertions for Data status and Actual. The full suite passed all 72 tests. The sandbox blocked merging the icon update from `origin/next` and committing the follow-up.
- 2026-12-12: Merged `next` (icons.json; dropped the reintroduced `_attr_icon`), checked every P1 unusable status maps to an option and no panel JS compares the old strings. Full suite: 72 passed, 5 subtests (claude).
