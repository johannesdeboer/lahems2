---
id: T-044
title: Make the coverage acceptance command work in the test venv
executor: claude
size: S
phase: 1
status: backlog
shape: ship
depends_on: []
files: [requirements-test.txt]
new_files: []
context: [Commands, Tests]
attempts: 0
---
## Goal

The coverage tasks (T-016 to T-020) run `pytest --cov=...`, but `pytest-cov` is not in
`requirements-test.txt`. With it installed, pytest stops before collection: the
`pytest_homeassistant` bootstrap imports bleak, and dbus_fast fails with
`TypeError: access must be a PropertyAccess class` (or, with dbus-fast 5.2,
`Annotated D-Bus type must include a DBusSignature annotation`). Without `--cov` the
suite passes. Find the cause, pin what is needed, and make the documented command work.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components.lahems2.battery_recorder', '--cov-report=term-missing', 'tests/test_battery_recorder.py']))"
```

## Context

Found during T-017 (2026-12-23). The venv had also drifted from HA's pins
(habluetooth 10.0.1, dbus-fast 5.2.0, bleak 3.1.0); installing with
`-c .venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt`
fixed the plain test run but not `--cov`. Workaround used for T-017: start
`coverage` from a pytest plugin's `pytest_configure` instead of `--cov`.

## Log

- 2026-12-23: created from T-017 (claude).
