---
id: T-032
title: Store the profile in one place with a migration
executor: claude
size: M
phase: 2
status: review
shape: ship
only: claude
depends_on: [T-031]
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/__init__.py, custom_components/lahems2/coordinator.py, custom_components/lahems2/battery_control.py, custom_components/lahems2/fleet_dispatch.py, custom_components/lahems2/diagnostics.py, tests/, docs/CONTEXT.md, CHANGELOG.md]
new_files: []
context: [Config flow, Profile and roles]
attempts: 0
---
## Goal

The options flow saves the whole profile into `entry.options`, leaving `entry.data` stale, and every read does `entry.options or entry.data`. Pick one place, bump the entry version and migrate in `async_migrate_entry`.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- A test migrates a v1 entry with options and checks data and options afterwards.

## Context

`entry.options or entry.data` is read in __init__.py, coordinator.py, config_flow.py (2x), battery_control.py, fleet_dispatch.py (2x) and diagnostics.py. Two are Live Mode checks (`live_mode_enabled`): claude only, and the migrated entry must keep `live_mode` and its confirmation. No config-flow collapse task exists; do this one on its own.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: Phase 1 review (T-027): ready after T-031 (both edit battery_control.py and fleet_dispatch.py). Listed every file that reads the profile (claude).
- 2026-12-24: profile now only in entry.data (entry v2); async_migrate_entry moves v1 options into data and clears options; options flow writes data and reloads; all 9 reads use entry.data; migration and newer-version tests added. Full suite: 158 passed (claude).
