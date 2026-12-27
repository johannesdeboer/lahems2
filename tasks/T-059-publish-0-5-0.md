---
id: T-059
title: "Publish stable 0.5.0 from main"
executor: johannes
size: S
phase: 2
status: ready
shape: scout
depends_on: [T-058]
files: []
new_files: [reports/T-059.md]
context: [CI and releases]
attempts: 0
---
## Goal

Release the tested version to every install, including the owner's home. Steps are in
`docs/RELEASING.md`, "Publish a stable release".

1. Merge `next` into `main` with **Create a merge commit**. Keep `next`.
2. Run **Actions → Release LAHEMS2** on branch `main`.
3. Make a full backup of the live Home Assistant, update it, and confirm Live Mode again after the
   battery readiness checks.

## Acceptance

```bash
test -s reports/T-059.md
git merge-base --is-ancestor v0.5.0 origin/main
```

- GitHub shows v0.5.0 as the latest release.
- `reports/T-059.md` says whether the live home updated and works in the mode it had before.

## Context

Between the tested beta and v0.5.0, only the manifest version may differ under
`custom_components/`: `git diff --stat v0.5.0-beta.2 origin/main -- custom_components`.

## Log

- 2026-12-27: Drafted on the owner's request (claude).
