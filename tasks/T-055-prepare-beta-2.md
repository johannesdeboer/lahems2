---
id: T-055
title: "Prepare 0.5.0-beta.2 and make next mergeable into main"
executor: claude
size: S
phase: 2
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/manifest.json, CHANGELOG.md, .github/workflows/release.yml]
new_files: []
context: [CI and releases]
only: claude
attempts: 0
---
## Goal

Everything built since 0.5.0-beta.1 is on `next` but in no release, and `next` conflicts with
`main` in one file. After this task the owner can publish 0.5.0-beta.2 from `next` and merge
`next` into `main` without a conflict. The owner approved this version number.

1. On the task branch, run `git merge origin/main`. The only expected conflict is
   `.github/workflows/release.yml`: keep the `next` version, with the actions pinned to commit ids.
2. Set `version` in the manifest to `0.5.0-beta.2`.
3. In `CHANGELOG.md`, move everything under `## [Unreleased]` into a new
   `## [0.5.0-beta.2] - <today>` section. Keep an empty `## [Unreleased]` above it.

## Acceptance

```bash
git merge-base --is-ancestor origin/main HEAD
git diff --exit-code origin/next -- .github/workflows/release.yml
python scripts/release_notes.py --branch next
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- Under `custom_components/`, only the manifest version differs from `origin/next`.
- The PR description asks the owner to merge with **Create a merge commit**; a squash loses the
  link to `main` and brings the conflict back.

## Context

`main` has two commits that `next` lacks (`ca9e2ca` and its merge `a5ef74c`, PR #29). They only
add an older `release.yml`. Escalate if any other file conflicts. Don't tag or release.

## Log

- 2026-12-27: Drafted on the owner's request (claude).
- 2026-12-27 (claude): Merged origin/main (only release.yml conflicted, next's version kept), set the manifest to 0.5.0-beta.2 and moved the changelog items. All acceptance commands pass; 204 tests passed.
