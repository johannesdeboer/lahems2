---
id: T-042
title: Move chart colours to CSS custom properties
executor: local
size: S
phase: 3
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/dashboard.js, custom_components/lahems2/battery-panel.js]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

Overview chart series use literal hex colours that ignore themes and dark mode. Define one colour token per flow (grid, solar, house, each battery, EV, heat) and use it on every screen.

## Acceptance

```bash
grep -nE '#[0-9a-fA-F]{6}' on the listed files finds hex values only in the token block
```

## Context

Token names and values come from docs/specs/ui.md (Phase 3).

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
