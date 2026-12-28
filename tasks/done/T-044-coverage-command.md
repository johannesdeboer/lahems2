---
id: T-044
title: Make the coverage acceptance command run locally
executor: claude
size: S
phase: 1
status: done
shape: ship
depends_on: []
files: [requirements-test.txt, tasks/]
new_files: []
context: [Commands, Tests]
attempts: 0
---
## Goal

The coverage tasks (T-016 to T-020) use `--cov=custom_components.lahems2.<module>`, which crashes before any test runs:
`requirements-test.txt` has no `pytest-cov`, and once it is installed, coverage resolves a dotted `--cov` name with
`importlib.util.find_spec`, which imports `custom_components.lahems2` and through it habluetooth, bleak and dbus_fast.
Coverage then deletes every module that import added (`coverage.misc.sys_modules_saved`). The compiled dbus_fast
keeps references to the deleted `dbus_fast.constants`, so the second import fails with
`TypeError: access must be a PropertyAccess class` (or a `DBusSignature` ValueError). Path form
`--cov=custom_components/lahems2` avoids the import and works.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components/lahems2', '--cov-report=term-missing']))"
```

- `pytest-cov` is in `requirements-test.txt`.
- Open coverage tasks use the path form of `--cov`, with `--cov-report=term-missing` and the module named in the check.

## Context

Also seen: a `.venv` that drifted past Home Assistant's pins (habluetooth 10, bleak 3.1) fails every test on
`habluetooth.util.recover_adapter`. Reinstall with
`uv pip install -r requirements-test.txt -c .venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt`.

## Log

- 2026-12-23: created while finishing T-019 (claude).
- 2026-12-23: closed by the Phase 1 review (T-027): acceptance already met on `next` (pytest-cov pinned in requirements-test.txt by T-020, path-form command runs: 153 passed, total 95%; no coverage task is still open) (claude).
