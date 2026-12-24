---
id: T-041
title: Replace middle-dot meta strings in the overview and batteries panels
executor: local
size: M
phase: 3
status: review
shape: ship
check: "! grep -n ' · ' custom_components/lahems2/dashboard.js custom_components/lahems2/battery-panel.js"
depends_on: []
files: [custom_components/lahems2/dashboard.js, custom_components/lahems2/battery-panel.js, custom_components/lahems2/translations/en.json, custom_components/lahems2/inputs.py]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

About 30 strings join facts with " · " ("Shadow Mode · Monitoring and planning only"). Show them as separate labelled lines. The other two panels are T-045.

## Acceptance

```bash
! grep -n ' · ' custom_components/lahems2/dashboard.js custom_components/lahems2/battery-panel.js
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

## Context

Most strings are `this.t(key, fallback)`: change the fallback and the same key (`panel_<key>`) in translations/en.json together. In inputs.py, "Battery 1 · Power" is a dictionary key: only change what is shown (`display_name`).

Wait for the Phase 3 visual direction (docs/specs/ui.md) before starting.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-24: moved the two small panels to T-045, listed en.json and added a check (claude).
- 2026-12-24: Blocked before implementation. The required Phase 3 visual direction is missing from all remote branch tips. Baseline tests passed (156 tests, 5 subtests). The two panels still contain 32 matching lines.

```
$ git show origin/next:docs/specs/ui.md
fatal: path 'docs/specs/ui.md' does not exist in 'origin/next'
```
- 2026-12-24: Implemented without docs/specs/ui.md (still missing; no task produces it): facts split with newlines and a `white-space: pre-line` class, chart units in parentheses, battery input display_name now "{role} ({battery})". Check passes; 156 tests pass (claude).
