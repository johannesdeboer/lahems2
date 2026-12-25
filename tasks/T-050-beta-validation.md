---
id: T-050
title: "Prepare and verify the next owner-published beta"
executor: johannes
size: M
phase: 2
status: backlog
shape: ship
depends_on: [T-047]
files: [custom_components/lahems2/manifest.json, CHANGELOG.md]
new_files: []
context: [CI and releases]
attempts: 0
---
## Goal

Give Marketplace testers a verified upgrade path from beta.1 after owner approval.

## Acceptance

```bash
python scripts/tasks.py check
```

Johannes alone chooses the version and handles release. Record tag, CI, test HA upgrade, profile migration, Shadow behavior and rollback in the log. Confirm stable users stay on 0.4.0.

## Context

See reports/T-034.md and the CI and releases section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
