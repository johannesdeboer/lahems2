---
id: T-057
title: "Publish 0.5.0-beta.2, merge next into main and test it"
executor: johannes
size: M
phase: 2
status: ready
shape: scout
depends_on: [T-055]
files: []
new_files: [reports/T-057.md]
context: [CI and releases]
attempts: 0
---
## Goal

Put the current work on `main` and test it on the test Home Assistant before it becomes a stable
release. Steps are in `docs/RELEASING.md`, "Publish a beta".

1. Run **Actions → Release LAHEMS2** on branch `next`.
2. Open a PR from `next` into `main` and merge it with **Create a merge commit**. Keep `next`:
   check that it still exists after the merge, and use **Restore branch** on the PR if it doesn't.
3. Update the test Home Assistant from 0.5.0-beta.1 to 0.5.0-beta.2 and do the checks below.

## Acceptance

```bash
test -s reports/T-057.md
git merge-base --is-ancestor v0.5.0-beta.2 origin/main
```

`reports/T-057.md` says pass or fail for each check:

- The update installs, and the settings from beta.1 are still there after the restart.
- Shadow Mode shows a plan and sends no commands to devices.
- Live Mode refuses battery commands until each battery passed its readiness check and Live Mode
  is confirmed again. After that, one supervised command on real hardware does what the panel says.
- A manual mode change is refused when battery readings are missing or older than two minutes.
- Going back works: restore the backup, and the old version runs with its old settings.
- The live home is still offered v0.4.0 as the latest stable release.

Set this task to `done` only when every check passes: that starts T-058. If one fails, leave it
open and ask for a fix task and a new beta.

## Context

Make a full backup first; the update moves the saved settings. These are also the checks that
T-050 left open: it was closed without a new beta. Don't put host names, IP addresses or real
entity ids in the report.

## Log

- 2026-12-27: Drafted on the owner's request (claude).
