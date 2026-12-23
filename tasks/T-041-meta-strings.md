---
id: T-041
title: Replace middle-dot meta strings and the check-mark symbol
executor: local
size: M
phase: 3
status: escalate
shape: ship
depends_on: []
files: [custom_components/lahems2/dashboard.js, custom_components/lahems2/battery-panel.js, custom_components/lahems2/meter-panel.js, custom_components/lahems2/fleet-test-panel.js, custom_components/lahems2/inputs.py]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

About 40 strings join facts with " · " ("Shadow Mode · Monitoring and planning only"). Show them as separate labelled lines, and replace "✓ Live" with plain text or an ha-icon.

## Acceptance

```bash
grep -c ' · ' on the listed JS files prints 0
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Wait for the Phase 3 visual direction (docs/specs/ui.md) before starting.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: Escalated before implementation. The required Phase 3 visual direction is missing locally and on next (66bdadb). Please provide the spec or waive the prerequisite.

```text
$ ls docs/specs/ui.md
ls: cannot access 'docs/specs/ui.md': No such file or directory
```
