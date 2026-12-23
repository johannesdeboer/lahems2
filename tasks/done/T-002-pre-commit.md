---
id: T-002
title: Add pre-commit with ruff, codespell and prettier checks
executor: local-llearner
size: S
phase: 0
status: review
shape: ship
depends_on: []
files: [pyproject.toml, .github/workflows/validate.yml]
new_files: [.pre-commit-config.yaml]
context: [Commands, CI and releases]
attempts: 0
---
## Goal

Add a pre-commit setup that every agent and CI runs, so formatting and simple lint never need a cloud model. Phase 0 adds the checks without reformatting the code base: a whole-repo reformat would conflict with every open task branch.

## Acceptance

```bash
pre-commit run --all-files
```

- CI has a `pre-commit` job that runs the same command and passes.

## Context

- `.pre-commit-config.yaml` with: `ruff` (lint only, rules `E9,F63,F7,F82`; no import sorting yet), `codespell` (skip `*.patch`, `*.json`; add Dutch energy words it flags to an ignore list in `pyproject.toml`), `prettier --check` limited to `.yml` and `.md` files under `.github/` and `docs/`, and the standard `check-yaml`, `end-of-file-fixer`, `trailing-whitespace` hooks.
- Put the ruff settings in `pyproject.toml` under `[tool.ruff]` (`target-version = "py314"`, `line-length = 120`).
- Pin every hook to a released tag (`rev:`), not a branch.
- If a hook fails on existing files, do not edit those files: add them to that hook's `exclude:` and list them in `## Log`. Do not run `ruff format`. A later task turns on `ruff format` and import sorting in one go.
- Add a `pre-commit` job to `validate.yml` using `actions/setup-python` and `pip install pre-commit`.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: added `.pre-commit-config.yaml` (pre-commit-hooks v6.0.0, ruff-pre-commit v0.17.8, codespell v2.4.3, mirrors-prettier v3.10.3), ruff and codespell settings in `pyproject.toml`, and a `pre-commit` CI job; `pre-commit run --all-files` passes, 136 tests pass. Excluded, not edited: trailing-whitespace `custom_components/lahems2/__init__.py`, `tests/test_remove_entry.py`, `docs/*.patch`; prettier `docs/ARCHITECTURE.md`, `docs/RELEASING.md`, `docs/USER-GUIDE.md`, `docs/energy-planning-roadmap.md`, `.github/workflows/release.yml`. codespell ignores `hass`, `fase`, `derails`. Prettier entry overridden to `--check` (the hook writes by default). Changed `'3.14'` to `"3.14"` in `validate.yml` (a file this task edits) instead of excluding it. (claude)
