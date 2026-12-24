---
id: T-042
title: Move the overview's chart colours to CSS custom properties
executor: local
size: S
phase: 3
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/dashboard.js]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

Overview chart series use literal hex colours that ignore themes and dark mode. Define one colour token per flow (grid, solar, house, each battery, EV, heat) in one `:host` block and use it on the overview. T-046 does the batteries panel.

## Acceptance

```bash
grep -nE '#[0-9a-fA-F]{6}' on custom_components/lahems2/dashboard.js finds hex values only in the token block
```

## Context

Token names and values come from docs/specs/ui.md (Phase 3).

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-24: split per file so a local model can hold it (claude).
