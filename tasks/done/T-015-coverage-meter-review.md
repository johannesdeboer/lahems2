---
id: T-015
title: Raise test coverage of meter_review.py to 95%
executor: local
size: S
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/meter_review.py]
new_files: [tests/test_meter_review.py]
context: [Commands, Tests, Inputs and readings]
attempts: 0
---
## Goal

Coverage of `meter_review.py` is low (v0.4.0 audit). Add focused tests so it reaches 95% or more, without changing the module unless a test exposes a real bug (then stop and escalate).

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components.lahems2.meter_review', '--cov-report=term-missing', 'tests/test_meter_review.py']))"  # TOTAL line for the module shows 95% or more
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Write `tests/test_meter_review.py`. Read the module and test every branch shown as missing by `--cov-report=term-missing`. Use the `hass` fixture only where the function needs Home Assistant. Do not edit the module.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-12: Replaced the local attempt (it patched a real `hass` and called the decorated handler, so it could not pass) with tests on the undecorated handler plus a non-admin rejection check. meter_review.py: 29 statements, 100% covered; full suite 82 passed, 5 subtests. Note: with pytest-cov installed, `--cov` fails at startup locally (dbus_fast ValueError while bleak loads); coverage was measured with the coverage API instead (claude).
