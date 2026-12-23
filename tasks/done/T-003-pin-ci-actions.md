---
id: T-003
title: Pin CI actions to commit SHAs and add Dependabot
executor: local-llearner
size: S
phase: 0
status: review
shape: ship
depends_on: []
files: [.github/workflows/validate.yml, .github/workflows/release.yml]
new_files: [.github/dependabot.yml]
context: [CI and releases]
attempts: 0
---
## Goal

CI uses `hacs/action@main` and `home-assistant/actions/hassfest@master`, which change under us. Pin every third-party action to a full commit SHA with the tag as a comment, and let Dependabot propose updates weekly.

## Acceptance

```bash
grep -nE 'uses: [^ ]+@(main|master|v[0-9]+)$' .github/workflows/*.yml  # prints nothing
```

- CI passes on the PR.

## Context

Get SHAs with `git ls-remote https://github.com/<owner>/<repo> <ref>`, e.g. `refs/heads/main` for hacs/action, `refs/heads/master` for home-assistant/actions, `refs/tags/v6` for actions/checkout. Write `uses: hacs/action@<40-char sha> # main 2026-12-xx`. Create `.github/dependabot.yml` with `package-ecosystem: github-actions`, `directory: /`, weekly, `target-branch: next`.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: pinned all third-party actions to commit SHAs (tag/branch in a comment), filled in the empty .github/dependabot.yml (github-actions, weekly, target next); acceptance grep prints nothing, full test suite passes (claude).
