# CLAUDE.md

@AGENTS.md

## Claude-specific notes

- You get the hard work: multi-file changes, Home Assistant internals, Live Mode
  safety code, visual panels, reviews and escalations. Local models get routine,
  test-verifiable tasks; do not do those unless the task is assigned to `claude`.
- Token budget: start from the task file and the `docs/CONTEXT.md` sections it
  names. Open other files only when the task needs them. End every session with a
  PR (or, for `scout` tasks, the report file in a PR).
- Escalations: when asked to handle escalated tasks, run
  `python scripts/tasks.py list --status escalate` and fix them in one session,
  one PR per task.
- Reviews of local PRs: batch them. Check the diff against the task's
  acceptance, the rules in AGENTS.md, and that tests really test the behaviour.
- Phase review tasks update the roadmap and the task files of
  later phases; they do not change code.
