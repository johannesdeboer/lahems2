---
id: T-045
title: Replace middle-dot meta strings in the meter and fleet-test panels
executor: local
size: S
phase: 3
status: review
shape: ship
check: "! grep -nE ' · |✓' custom_components/lahems2/meter-panel.js custom_components/lahems2/fleet-test-panel.js"
depends_on: []
files: [custom_components/lahems2/meter-panel.js, custom_components/lahems2/fleet-test-panel.js]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

Five places join facts with " · " ("Net grid 200 W · sensor.grid_power"). Show them as separate labelled lines, and replace "✓ Live" with plain text or an ha-icon.

## Acceptance

```bash
! grep -nE ' · |✓' custom_components/lahems2/meter-panel.js custom_components/lahems2/fleet-test-panel.js
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Wait for the Phase 3 visual direction (docs/specs/ui.md) before starting.

## Insights

- 2026-12-24, from T-041: Reuse the approach from T-041: join facts with "\n", add `.lines { white-space: pre-line; }`, and put units in brackets for SVG labels. `docs/specs/ui.md` still does not exist.

## Log

- 2026-12-24: split off from T-041 so a local model can hold it (claude).
- 2026-12-24: Used the T-041 guidance while docs/specs/ui.md is absent. Split five summaries into labelled lines and used plain Live text. Grep, Node syntax and rendering checks, and all 158 tests passed.
