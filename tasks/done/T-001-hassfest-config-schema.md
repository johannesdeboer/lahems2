---
id: T-001
title: Clear the hassfest CONFIG_SCHEMA warning
executor: local-llearner
size: S
phase: 0
status: done
shape: ship
depends_on: []
files: [custom_components/lahems2/__init__.py]
new_files: []
context: [Commands, Integration setup]
attempts: 0
---
## Goal

hassfest warns that `async_setup` is defined without a `CONFIG_SCHEMA`. LAHEMS2 is set up only from the UI, so declare that and clear the warning.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- In CI, the hassfest job log shows no CONFIG_SCHEMA warning.

## Context

Add `import homeassistant.helpers.config_validation as cv` and `CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)` in `__init__.py` (import `DOMAIN` from `.const`). Nothing else changes. This is the first trial task for the local pipeline: keep the diff to those lines.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: escalated (no-op run); CONFIG_SCHEMA was already added in c965832 on next. Verified tests pass (147 passed); closed (claude).
