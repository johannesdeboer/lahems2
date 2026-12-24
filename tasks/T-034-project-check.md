---
id: T-034
title: "Phase 2 check: compare the project with its plan and test-run it"
executor: claude
size: M
phase: 2
status: review
shape: ship
depends_on: []
files: [tasks/, README.md]
new_files: [reports/T-034.md]
context: [Commands]
only: claude
attempts: 0
---
## Goal

The owner wants to know how the whole project stands: what is finished, what deviates from the
plan or the rules, and whether the result works when it really runs. Merged tasks and passing
tests don't prove that. The result is a report plus draft tasks that the owner accepts by merging.

Change no code. Fixes become draft tasks.

1. **Plan.** List every goal and gate in the plan. For each: done, partly, not started, or
   changed, with evidence (a file, a test, something you saw). Look for goals that have no task.
2. **Finished tasks.** Check in the code that the result of each task since the last check is
   really there. Name what was closed without it.
3. **Rules.** Check the code against `AGENTS.md`, and the docs against the code.
4. **Test run.** Run the project the way its user would, with the command under Context. Look at
   every screenshot yourself: a passed check doesn't mean the screen is right.
5. **Report.** Write `reports/T-034.md`: a short answer first, then findings in order of
   importance, each with evidence and the task that solves it. Say what you could not check.
6. **Tasks.** Write a file per finding worth solving, from `tasks/TEMPLATE.md`, with
   `status: backlog`. Combine small ones. Change open tasks that no longer fit. Put a question
   that only the owner can answer in the report, not in a task.

## Acceptance

```bash
python scripts/tasks.py check
```

- The report covers all six steps, and the test run's result is in it, also when it failed.
- The PR changes only `reports/`, `tasks/` and the roadmap table and test numbers in `README.md`.
- The PR description lists the draft tasks in one line each, so the owner can choose.

## Context

Specific to LAHEMS2:

- Plan: the Roadmap table in `README.md` and `docs/energy-planning-roadmap.md`. Last check:
  `reports/T-027.md`.
- Test run, from the project folder:

  ```bash
  uv pip install -p .venv/bin/python playwright
  .venv/bin/python -m playwright install chromium
  .venv/bin/python scripts/test_run.py
  ```

  It prints where the report and screenshots are. On the coordinator that is the job's own folder,
  so the owner can download them from the job page. Don't commit them. Exit code 1 means a check
  failed: that is a finding, not a reason to stop. If the browser can't start because system
  libraries are missing, finish the rest and name the missing step in the report.
- The test run uses one made-up home. It does not cover Live Mode, real batteries, or the energy
  plan, which needs days of history. Say so in the report.
- Known on 2026-12-24, confirm and turn into tasks: the overview shows the raw text `check_inputs`
  under Data status; setup requires a thermostat, an indoor temperature and a grid meter, while the
  Phase 2 gate is a home with one battery and a price sensor; brand profiles, discovery, a shorter
  setup and the battery commissioning test have no task; there is no beta since 0.5.0-beta.1; the
  README's test numbers and phase table are out of date.
- Run this while no other LAHEMS2 job runs, so new task numbers can't collide.

## Log

- 2026-12-24: created, together with `scripts/test_run.py` (claude).
- 2026-12-24: Codex reviewed the roadmap and screenshots, updated README and drafted 12 tasks. Task validation passed, 159 tests passed, browser checks 11 of 13 with check_inputs at both widths.
