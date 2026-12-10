---
id: T-011
title: Stop rebroadcasting large sensor attributes on every input change
executor: claude
size: M
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/sensor.py, custom_components/lahems2/dashboard.js, custom_components/lahems2/battery-panel.js, custom_components/lahems2/__init__.py]
new_files: [custom_components/lahems2/websocket.py, tests/test_attribute_size.py]
context: [Snapshot coordinator and sensors, Frontend panels, Integration setup]
attempts: 0
---
## Goal

Every watched state change rebuilds the snapshot and rewrites all sensors; with phase meters reporting every second, `Energy balance` pushes the shadow plan, battery coordination and fleet offers to every open frontend about once a second, and `extra_state_attributes` recomputes `fleet_offers` (with registry lookups) on each write. Move bulk data to a websocket subscription the panels use, keep attributes small, and debounce refreshes.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- A new test asserts the JSON size of every LAHEMS2 sensor's attributes stays under 2 KB after a refresh with two batteries and a 24 h plan.
- A test shows ten input changes within one second cause at most one snapshot rebuild.

## Context

Add `lahems2/subscribe_snapshot` (websocket_api.async_response, `connection.subscriptions`) that sends the current plan/coordination payload and then updates. `fleet_offers` must be computed once per refresh, not per property read. Use `homeassistant.helpers.debounce.Debouncer` (cooldown about 2 s, immediate first call). Keep `_unrecorded_attributes`.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-10: Escalated before implementation. `tests/test_milestone.py` asserts full `shadow_plan` attributes (lines 579, 585 and 632), including plan detail the task explicitly moves to the websocket. Updating those assertions requires adding the file to the task allowlist. The coordinator and panel changes also require updating the prescribed `docs/CONTEXT.md` sections, which are outside the allowlist. No test command failed. Baseline `.venv/bin/python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['-q', '-x']))"` passed with 67 tests and 5 subtests.
- 2026-12-10: Moved bulk details to a permission-checked websocket subscription, cached fleet offers at publication, and debounced input refreshes. Updated the existing assertions and documentation after the owner follow-up. Both Python test commands passed (69 tests and 5 subtests in the fail-fast run), along with 2 battery panel tests.
