---
id: T-026
title: Delete the battery predictions file when LAHEMS2 is removed
executor: local
size: S
phase: 1
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/__init__.py, custom_components/lahems2/battery_recorder.py]
new_files: [tests/test_remove_entry.py]
context: [Integration setup, Recorder and history]
attempts: 0
---
## Goal

The battery predictions Store file (`lahems2.<entry_id>.battery_predictions`) stays on disk after the integration is removed.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['tests/test_remove_entry.py', '-q']))"
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Add `async_remove_entry(hass, entry)` in `__init__.py` that calls `Store(...).async_remove()` with the same version and key as `BatteryRecorder`. Put the key in one helper in `battery_recorder.py` so both use it.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
