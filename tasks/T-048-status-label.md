---
id: T-048
title: "Show translated Data status on the overview"
executor: codex
size: M
phase: 2
status: review
shape: ship
depends_on: [T-051]
files: [custom_components/lahems2/dashboard.js, custom_components/lahems2/translations/en.json, scripts/test_run.py, docs/CONTEXT.md, CHANGELOG.md]
new_files: []
context: [Frontend panels]
attempts: 0
---
## Goal

Render the localized sensor state in dashboard.js instead of passing the enum through usableState.

## Acceptance

```bash
python scripts/test_run.py
```

Test ready, check_inputs, unavailable and unknown. Check both widths with scripts/test_run.py and retain the internal-name assertion. Use readable fallback text.

## Context

See reports/T-034.md and the Frontend panels section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
- 2026-12-24: Formatted Data status with readable fallbacks and tested both widths. All 25 browser checks, 159 tests and 5 subtests passed.
