---
id: T-018
title: Raise test coverage of fleet_test.py to 95%
executor: local
size: S
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/fleet_test.py]
new_files: [tests/test_fleet_test.py]
context: [Commands, Tests, Battery commands and Live Mode]
attempts: 0
---
## Goal

Coverage of `fleet_test.py` is low (v0.4.0 audit). Add focused tests so it reaches 95% or more, without changing the module unless a test exposes a real bug (then stop and escalate).

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components.lahems2.fleet_test', '--cov-report=term-missing', 'tests/test_fleet_test.py']))"  # TOTAL line for the module shows 95% or more
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Write `tests/test_fleet_test.py`. Read the module and test every branch shown as missing by `--cov-report=term-missing`. Use the `hass` fixture only where the function needs Home Assistant. Do not edit the module.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: wrote tests/test_fleet_test.py (candidate entities, report with and without meter status, websocket unavailable/success/invalid mode/non-admin); fleet_test.py at 100% coverage, 89 tests pass. `--cov` via pytest-cov crashes on dbus_fast import in this venv, so coverage was measured with `coverage run` (claude).
