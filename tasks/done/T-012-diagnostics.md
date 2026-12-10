---
id: T-012
title: Add diagnostics with redaction
executor: local
size: S
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/fleet_test.py]
new_files: [custom_components/lahems2/diagnostics.py, tests/test_diagnostics.py]
context: [Commands, Tests, Battery commands and Live Mode]
attempts: 0
---
## Goal

Users and agents need a safe dump of the setup for bug reports and test fixtures. Add the HA diagnostics platform: the profile (entity ids kept, names and areas redacted), the latest snapshot summary and the fleet test report.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['tests/test_diagnostics.py', '-q']))"
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Implement `async_get_config_entry_diagnostics(hass, entry)` in `diagnostics.py` using `homeassistant.components.diagnostics.async_redact_data`. Reuse `fleet_test_report` from `fleet_test.py` (read-only). Redact keys: `area`, `name`, `latitude`, `longitude`, any key containing `token` or `password`. Test with `pytest_homeassistant` `MockConfigEntry`, modelled on the setup in `tests/test_milestone.py`. Reviewed by Claude in a batch.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-10: escalated (local attempt left empty files); added diagnostics.py and tests, redacting names, areas, places and token/password keys; tests pass (claude).
