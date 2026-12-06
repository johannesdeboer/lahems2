---
id: T-013
title: Move entity icons to icons.json
executor: local
size: S
phase: 1
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/sensor.py]
new_files: [custom_components/lahems2/icons.json]
context: [Snapshot coordinator and sensors]
attempts: 0
---
## Goal

Icons are set in code with `_attr_icon`. Home Assistant's icon translations (`icons.json`) let icons follow state and are a Gold quality-scale rule.

## Acceptance

```bash
grep -n '_attr_icon' custom_components/lahems2/sensor.py  # prints nothing
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Create `icons.json` with `{"entity": {"sensor": {"<translation_key>": {"default": "mdi:..."}}}}` for every translation key in `translations/en.json` → `entity.sensor`, using the icons currently in `sensor.py`. `ConfiguredInput` mirrors may keep a computed icon if they have no translation key; leave them and note it in the Log.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
