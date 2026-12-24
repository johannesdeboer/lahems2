---
id: T-049
title: "Align contributor and setup docs with the current integration"
executor: codex
size: M
phase: 2
status: backlog
shape: ship
depends_on: []
files: [docs/ARCHITECTURE.md, README.md, custom_components/lahems2/quality_scale.yaml, custom_components/lahems2/lahems2-dashboard.yaml, docs/CONTEXT.md, CHANGELOG.md]
new_files: []
context: [Profile and roles, Snapshot coordinator and sensors]
attempts: 0
---
## Goal

Correct the profile, lease, coordinator diagram, completed coverage work and obsolete structural debt. Check repair-issues against the actual rule and update the status or explain remaining work.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

Trace every correction to code. Clarify manual versus fleet checks, remove the EcoFlow-only view title while retaining legacy routing and document outstanding brand support. Verify YAML and run CI hassfest.

## Context

See reports/T-034.md and the Profile and roles, Snapshot coordinator and sensors section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
