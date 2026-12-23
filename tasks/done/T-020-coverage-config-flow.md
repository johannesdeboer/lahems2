---
id: T-020
title: Cover every config flow branch
executor: local
size: M
phase: 1
status: review
shape: ship
depends_on: [T-015]
files: [custom_components/lahems2/config_flow.py]
new_files: [tests/test_config_flow.py]
context: [Commands, Tests, Config flow]
attempts: 0
---
## Goal

The quality scale asks for full test coverage of the config flow; it is at 87%. Cover the remaining steps and error branches.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components', '--cov-report=term-missing']))"  # config_flow.py 98% or more
```

## Context

Add `tests/test_config_flow.py`; reuse helpers from `tests/test_milestone.py` (import them, do not copy). If a branch is unreachable, list it in the Log rather than forcing it. Escalate after two failed attempts: this one is hard for small models.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: replaced local's invented tests with `tests/test_config_flow.py` (11 flow tests reusing `test_milestone` helpers); config_flow.py 87% -> 99%, 93 tests pass. Pinned bleak, dbus-fast, habluetooth and bluetooth-auto-recovery to HA 2026.11.1's constraints and added pytest-cov in `requirements-test.txt` (CI failed on habluetooth 10). Acceptance now uses `--cov=custom_components`: the dotted module form crashes in dbus_fast. Unreachable: lines 588-589 and 595 (`energy_import` rejecting a proposed source), because proposals pass the same role check first (claude).
