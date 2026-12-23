---
id: T-017
title: Raise test coverage of battery_recorder.py to 95%
executor: local
size: S
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/battery_recorder.py]
new_files: [tests/test_battery_recorder.py]
context: [Commands, Tests, Recorder and history]
attempts: 0
---
## Goal

Coverage of `battery_recorder.py` is low (v0.4.0 audit). Add focused tests so it reaches 95% or more, without changing the module unless a test exposes a real bug (then stop and escalate).

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components.lahems2.battery_recorder', '--cov-report=term-missing', 'tests/test_battery_recorder.py']))"  # TOTAL line for the module shows 95% or more
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Write `tests/test_battery_recorder.py`. Read the module and test every branch shown as missing by `--cov-report=term-missing`. Use the `hass` fixture only where the function needs Home Assistant. Cover load/save of the Store and the compare path. Do not edit the module.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: claude: local left an empty test file. Wrote tests/test_battery_recorder.py (Store load/save, prune, sources, compare with mocked Recorder); battery_recorder.py at 100%, full suite 87 passed. The `--cov` command fails before collection in this venv (dbus_fast import error, see T-044), so coverage was measured by starting coverage from a pytest plugin.
