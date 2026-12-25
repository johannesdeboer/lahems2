---
id: T-036
title: "Add validated battery brand profiles"
executor: codex
size: M
phase: 2
status: review
shape: ship
depends_on: [T-035]
files: [custom_components/lahems2/sources.py, docs/USER-GUIDE.md, docs/CONTEXT.md, CHANGELOG.md]
new_files: [custom_components/lahems2/profiles.py, custom_components/lahems2/profiles/ecoflow.yaml, custom_components/lahems2/profiles/sessy.yaml, tests/test_profiles.py]
context: [Profile and roles]
attempts: 0
---
## Goal

Define a data-only YAML schema and loader for EcoFlow and Sessy using documented metadata. Preserve generic manual setup.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Test valid profiles, bad units, duplicate roles and unknown models. Load outside the event loop. Record evidence and unverified brands in the guide. Never infer control permission.

## Context

See reports/T-034.md and the Profile and roles section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
- 2026-12-24: Validated EcoFlow and Sessy sensor hints, moved loading to the executor and documented evidence. Full suite passed (165 tests and 5 subtests).
