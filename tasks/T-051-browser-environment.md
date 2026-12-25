---
id: T-051
title: "Make the browser run reproducible from a clean environment"
executor: codex
size: M
phase: 2
status: review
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
- 2026-12-24: Pinned browser dependencies, documented setup and verified missing-import reporting and timeout captures. All 159 tests passed. Two clean-environment runs reached all panels and grid refresh but exited 1 on the existing T-048 overview text at both sizes.

```text
python scripts/test_run.py
ok    Home Assistant starts with LAHEMS2
ok    setup completes: 6 steps: area → temperatures (requires indoor_temperature) → heat (requires thermostat) → energy (requires grid_meter) → battery → review
ok    LAHEMS2 is loaded: loaded
ok    lahems2-overview on desktop opens
FAIL  lahems2-overview on desktop shows no internal names: check_inputs
ok    lahems2-batteries on desktop opens
ok    lahems2-batteries on desktop shows no internal names
ok    the overview follows a changed grid reading
ok    lahems2-overview on phone opens
FAIL  lahems2-overview on phone shows no internal names: check_inputs
ok    lahems2-batteries on phone opens
ok    lahems2-batteries on phone shows no internal names
ok    no LAHEMS2 errors in the Home Assistant log
ok    no Home Assistant websocket errors

Test run: 12 of 14 checks passed. Report and screenshots: /home/agent/.pcoord/jobs/166/files
```
