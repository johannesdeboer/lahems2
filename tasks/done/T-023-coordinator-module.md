---
id: T-023
title: Move the coordinator to coordinator.py with a typed config entry
executor: claude
size: M
phase: 1
status: review
shape: ship
depends_on: [T-011, T-014]
files: [custom_components/lahems2/sensor.py, custom_components/lahems2/__init__.py]
new_files: [custom_components/lahems2/coordinator.py]
context: [Snapshot coordinator and sensors, Integration setup]
attempts: 0
---
## Goal

Bronze/Silver quality-scale items: the coordinator lives in `sensor.py`, the config entry is untyped, `PARALLEL_UPDATES` is unset, and `sensor.py` reaches into `coordinator._inputs`. Move `SnapshotCoordinator` to `coordinator.py`, add `type Lahems2ConfigEntry = ConfigEntry[SnapshotCoordinator]`, create the coordinator in `async_setup_entry` of `__init__.py`, set `PARALLEL_UPDATES = 0`, and expose what sensors need through public methods.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
grep -n '_inputs' custom_components/lahems2/sensor.py  # prints nothing
```

## Context

Pure move plus wiring; no behaviour change. Do it after T-011 and T-014 to avoid conflicts.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: moved SnapshotCoordinator to coordinator.py with Lahems2ConfigEntry, created it in __init__.py, set PARALLEL_UPDATES = 0, added battery_names(); repointed test patches to coordinator; 82 tests pass, sensor.py has no _inputs (claude).
