---
id: T-019
title: Raise test coverage of inputs.py and sources.py to 95%
executor: local
size: M
phase: 1
status: backlog
shape: ship
depends_on: [T-015]
files: [custom_components/lahems2/inputs.py, custom_components/lahems2/sources.py]
new_files: [tests/test_inputs.py, tests/test_sources.py]
context: [Commands, Tests, Inputs and readings]
attempts: 0
---
## Goal

`sources.py` (76%) and `inputs.py` (81%) are below target. Add tests for the missing branches.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components.lahems2.inputs', '--cov=custom_components.lahems2.sources', '--cov-report=term-missing']))"  # both 95% or more
```

## Context

New files `tests/test_inputs.py` and `tests/test_sources.py`. Use registries from `homeassistant.helpers` (area, device, entity) with the `hass` fixture. Do not edit the modules.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
