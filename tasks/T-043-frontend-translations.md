---
id: T-043
title: Translate panel text through hass.localize
executor: claude
size: M
phase: 3
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/dashboard.js, custom_components/lahems2/battery-panel.js, custom_components/lahems2/translations/en.json]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

All panel text is English literals in JavaScript. Route it through translations so Dutch (Phase 4) is possible, and format money with Intl currency in the user's locale.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Custom panels cannot use the integration's translations directly; decide between a websocket `lahems2/translations` command or `hass.localize` with `component.lahems2.*` keys in the Phase 3 spec.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: Routed both panels through hass.localize and HA frontend/get_translations with English fallback, formatted money with Intl, and left command methods unchanged. Both pytest runs passed (156 tests), as did Node and inline locale and catalog checks.
