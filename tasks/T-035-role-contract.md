---
id: T-035
title: "Recover the missing role specification"
executor: codex
size: M
phase: 2
status: backlog
shape: scout
depends_on: []
files: []
new_files: [docs/specs/roles.md]
context: [Profile and roles, Inputs and readings]
attempts: 0
---
## Goal

Reconcile T-021 with const.py and sources.py before defining brand mappings.

## Acceptance

```bash
test -s docs/specs/roles.md
```

Use one row per role covering units, sign, device class, freshness, required conditions and metadata matching. Include ownership, capability tiers, ambiguous matches and a battery-only example. Keep under four pages and request owner review.

## Context

See reports/T-034.md and the Profile and roles, Inputs and readings section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
