---
id: T-032
title: Store the profile in one place with a migration
executor: claude
size: M
phase: 2
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/__init__.py, custom_components/lahems2/sensor.py]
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

Plan together with the Phase 2 config-flow collapse; it may replace most of this.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
