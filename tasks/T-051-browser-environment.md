---
id: T-051
title: "Make the browser run reproducible from a clean environment"
executor: codex
size: M
phase: 2
status: backlog
shape: ship
depends_on: []
files: [scripts/test_run.py, docs/CONTEXT.md, requirements-test.txt]
new_files: [requirements-browser.txt]
context: [Commands]
attempts: 0
---
## Goal

Document and install the optional HA dependencies needed by the test frontend separately from the integration.

## Acceptance

```bash
python scripts/test_run.py
```

In a fresh Python 3.14 environment follow Commands, open both panels at both sizes and verify grid refresh. Surface websocket bootstrap errors and save a diagnostic screenshot on timeout. Retain all content checks.

## Context

See reports/T-034.md and the Commands section(s) of docs/CONTEXT.md.

## Log

- 2026-12-24: Drafted in T-034.
