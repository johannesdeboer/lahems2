---
id: T-040
title: Give every panel control a visible keyboard focus style
executor: local
size: S
phase: 3
status: backlog
shape: ship
depends_on: []
files: [custom_components/lahems2/dashboard.js, custom_components/lahems2/meter-panel.js, custom_components/lahems2/fleet-test-panel.js]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

Hallmark floor item: the overview's strategy buttons and select, and all meter check and fleet test controls, have no `:focus-visible` style.

## Acceptance

```bash
grep -c ':focus-visible' on each listed file is 1 or more
```

- Tab through each panel on the test HA: the focused control is always visible.

## Context

Copy the style the batteries panel uses (outline with `var(--primary-color)`, 2px, offset 2px). May be superseded by the Phase 3 panel rebuild.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
