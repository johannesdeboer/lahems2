---
id: T-025
title: Make mirror sensors unavailable when their source is
executor: local
size: S
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/sensor.py]
new_files: [tests/test_mirror_unavailable.py]
context: [Snapshot coordinator and sensors, Tests]
attempts: 0
---
## Goal

Silver rule entity-unavailable: `ConfiguredInput` mirror sensors return `None` instead of becoming unavailable when the source entity is unavailable or missing.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['tests/test_mirror_unavailable.py', '-q']))"
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Override `available` in `ConfiguredInput`: `super().available and` the source reading exists and is not `unavailable`. Test by setting the source state to `unavailable` with `hass.states.async_set` and checking the mirror's state is `unavailable`.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: ConfiguredInput.available is False for snapshot statuses with no source state (Unavailable, missing, removed, disabled); replaced the broken local test with a setup-based one; 136 passed (claude).
