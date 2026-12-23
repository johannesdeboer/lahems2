---
id: T-016
title: Raise test coverage of thermal_history.py to 95%
executor: local
size: S
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/thermal_history.py]
new_files: [tests/test_thermal_history.py]
context: [Commands, Tests, Recorder and history]
attempts: 0
---
## Goal

Coverage of `thermal_history.py` is low (v0.4.0 audit). Add focused tests so it reaches 95% or more, without changing the module unless a test exposes a real bug (then stop and escalate).

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components.lahems2.thermal_history', '--cov-report=term-missing', 'tests/test_thermal_history.py']))"  # TOTAL line for the module shows 95% or more
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Write `tests/test_thermal_history.py`. Read the module and test every branch shown as missing by `--cov-report=term-missing`. Use the `hass` fixture only where the function needs Home Assistant. Use made-up Recorder rows; patch `history.get_significant_states`. Do not edit the module.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: added tests/test_thermal_history.py (8 tests, made-up Recorder rows, patched get_significant_states and fit); thermal_history.py at 100% line and branch coverage, full suite 90 passed; module unchanged (claude).
- 2026-12-23: CI failed on every test (habluetooth 10.x lacks recover_adapter used by pytest-homeassistant); pinned bleak, bluetooth-auto-recovery, dbus-fast, habluetooth in requirements-test.txt to HA constraints; fresh venv 90 passed (claude).
