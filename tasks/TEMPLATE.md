---
id: T-0xx
title: Short imperative title
executor: auto           # auto (the coordinator picks) | claude | codex | chatgpt | local | local-llearner | local-gamepc | johannes
size: S                  # S (<1 h model time) | M (one session) | L (split it)
phase: 1
status: backlog          # backlog | ready | in-progress | waiting-for-limit | review | escalate | done
shape: ship              # ship (ends in a code PR) | scout (ends in a report/spec file)
depends_on: []           # task ids that must be done first
files: []                # existing files (or folders, ending in /) the executor may edit
new_files: []            # files the executor may create
context: []              # docs/CONTEXT.md section headings to read
# Optional, read by the coordinator when it divides and checks the work:
# only: claude           # no other agent may do this (Live Mode code, settings migrations)
# web: true              # needs to look things up online, so not for a local model
# check: "! grep -n 'x' custom_components/lahems2/y.js"   # must also pass before a PR opens
attempts: 0              # failed CI runs; at 2 a local task escalates
---
## Goal

One paragraph: what changes for the user or the code, and why.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['tests/test_x.py','-q']))"
```

Plus any check a reviewer can do by eye, as a short list.

## Context

Hints that are not in docs/CONTEXT.md: function names, pitfalls, links.

## Log

<!-- Executors append one line per attempt: date, executor, result. -->
