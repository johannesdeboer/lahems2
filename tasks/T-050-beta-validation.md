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
- 2026-12-24: Blocked at c1bfa0b by T-047 (ready) and pending owner version selection. Local manifest and latest beta tag remain 0.5.0-beta.1 (v0.5.0-beta.1). No new tag or release CI run. Local origin/main and v0.4.0 both declare 0.4.0, unchanged for stable users. Local pytest passed 159 tests and 5 subtests (6 warnings), including v1 profile migration preserving Live and Shadow blocking dispatch. Test HA Marketplace upgrade from beta.1, migrated profile inspection, read-only Shadow verification, rollback and stable Marketplace check remain unverified. No command failed.
- 2026-12-24 (claude): Rechecked at 209afca: remote tags end at v0.5.0-beta.1 and v0.4.0; v0.4.0 and origin/main manifests still say 0.4.0; suite 159 passed. No agent work left: back to backlog until T-047 is done and Johannes picks the version, tags, runs release CI and does the test HA checks above.
