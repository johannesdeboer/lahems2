---
id: T-020
title: Cover every config flow branch
executor: local
size: M
phase: 1
status: backlog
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
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['--cov=custom_components.lahems2.config_flow', '--cov-report=term-missing']))"  # 98% or more
```

## Context

Add `tests/test_config_flow.py`; reuse helpers from `tests/test_milestone.py` (import them, do not copy). If a branch is unreachable, list it in the Log rather than forcing it. Escalate after two failed attempts: this one is hard for small models.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
