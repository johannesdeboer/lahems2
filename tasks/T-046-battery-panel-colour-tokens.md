---
id: T-046
title: Move the batteries panel's chart colours to CSS custom properties
executor: local
size: S
phase: 3
status: review
shape: ship
depends_on: [T-042]
files: [custom_components/lahems2/battery-panel.js]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

The batteries panel's chart series use literal hex colours that ignore themes and dark mode. Use the same colour tokens, with the same names and values, as T-042 put in the overview panel.

## Acceptance

```bash
grep -nE '#[0-9a-fA-F]{6}' on custom_components/lahems2/battery-panel.js finds hex values only in the token block
```

## Context

Token names and values come from docs/specs/ui.md (Phase 3).

## Insights

- 2026-12-24, from T-041: `docs/specs/ui.md` does not exist yet, and no open task creates it. The owner has to supply it or waive the wait before token names can come from it.

## Log

- 2026-12-24: split off from T-042 so a local model can hold it (claude).
- 2026-12-24: Moved chart colours to CSS variables with overview defaults. Hex check, token comparison and full suite passed (158 tests).
