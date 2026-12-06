---
id: T-031
title: Group hass.data keys under one typed object
executor: claude
size: S
phase: 2
status: backlog
shape: ship
depends_on: [T-022]
files: [custom_components/lahems2/battery_control.py, custom_components/lahems2/fleet_dispatch.py, custom_components/lahems2/meter_review.py, custom_components/lahems2/const.py]
new_files: []
context: [Battery commands and Live Mode]
attempts: 0
---
## Goal

Five loose `hass.data` keys (fleet lease, pending NoM, battery mode lock, meter reviews). Group them in one dataclass under a `HassKey` so the Live Mode state is in one place.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Touches Live Mode code: claude only. Combine with T-022's persisted lease if that landed first.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
