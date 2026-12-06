---
id: T-005
title: Phase 0 review: update the roadmap
executor: claude
size: S
phase: 0
status: backlog
shape: scout
depends_on: [T-001, T-002, T-003, T-004]
files: [tasks/]
new_files: []
context: [Commands]
attempts: 0
---
## Goal

After the Phase 0 gate (a local model picked up a task file, opened a PR and CI ran on it), review what happened: which local tasks passed first time, which escalated and why, token use per cloud session. Update the roadmap and the Phase 1 task files (executor, size, order) accordingly. Johannes approves before Phase 1 starts.

## Acceptance

- Roadmap doc updated with a 'Phase 0 review' section.
- Phase 1 task files adjusted and set to `ready` in one PR.

## Context

The roadmap is the Claude Doc linked in the project (not in this repo): update it there. In the repo, edit any task file under `tasks/` (executor, size, order, status) and add new ones from `tasks/TEMPLATE.md`. Inputs: `python scripts/tasks.py list`, the `## Log` sections of T-001 to T-004, the PRs into `next`, and the coordinator logs.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
