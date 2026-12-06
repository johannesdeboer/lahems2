---
id: T-033
title: Add quality_scale.yaml
executor: local
size: S
phase: 2
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/manifest.json]
new_files: [custom_components/lahems2/quality_scale.yaml]
context: [Integration setup]
attempts: 0
---
## Goal

Add `quality_scale.yaml` listing every Integration Quality Scale rule as done, todo or exempt (with a comment), so hassfest tracks progress.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- hassfest in CI passes.

## Context

Use the v0.4.0 audit table (Bronze to Platinum) as the starting status; mark rules done only if the code shows it.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
