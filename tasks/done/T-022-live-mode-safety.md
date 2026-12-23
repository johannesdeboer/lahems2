---
id: T-022
title: Confirm Live Mode and persist the fleet lease across restarts
executor: claude
size: M
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/config_flow.py, custom_components/lahems2/battery_control.py, custom_components/lahems2/fleet_dispatch.py, custom_components/lahems2/translations/en.json]
new_files: [tests/test_live_mode_safety.py]
context: [Battery commands and Live Mode, Config flow]
attempts: 0
---
## Goal

Two hardening items from the audit. (1) Switching to Live Mode is one dropdown with no confirmation; add a confirm step listing what Live Mode may do. (2) The fleet lease and pending flag live only in `hass.data`, so after a restart during an active fleet quarter manual commands are allowed again before the quarter ends; persist the lease (Store) or block commands for one quarter after start-up.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- New tests: choosing Live Mode without confirming keeps Shadow Mode; a lease saved before a simulated restart still blocks `lahems2/battery_mode` until it expires.

## Context

Do not weaken any existing check (admin, lock, request id). Use `homeassistant.helpers.storage.Store`, keyed per entry. Johannes tests on real hardware before the next beta.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: added the live_mode_confirm options step (unconfirmed aborts in Shadow Mode) and persisted the fleet lease in a per-entry Store, restored by both battery commands; also updated two Live Mode flow tests in tests/test_milestone.py, docs/CONTEXT.md and CHANGELOG.md. Full suite: 85 passed (claude).
