# Tasks

Every piece of work on LAHEMS2 is one file here: `T-0xx-short-name.md`, using
[TEMPLATE.md](TEMPLATE.md). The repo is the only shared state between Claude,
ChatGPT/Codex, local models and Johannes, so anyone can stop and anyone else can
continue. Rules for executors are in [../AGENTS.md](../AGENTS.md).

## Lifecycle

```
backlog → ready → in-progress → review → done (file moves to tasks/done/)
                        │  ▲
                        ▼  │ (limit reset)
              waiting-for-limit
                        │
                        └→ escalate (2 failed attempts, or blocked) → next agent: local, codex, claude
```

- **backlog**: written but not scheduled; usually a later phase.
- **ready**: may be started once every `depends_on` task is done.
- **review**: PR open into `next`; Johannes (or a batched Claude review) checks it.
- **done**: merged. Move the file to `tasks/done/` and add a one-line result to `## Log`.

## Executors

| Executor | Who | Gets |
| --- | --- | --- |
| `claude` | Claude Code (cloud project or CLI in CloudCLI) | multi-file code, HA internals, Live Mode safety, panels, reviews |
| `codex` | Codex CLI in CloudCLI | scoped code tasks too big for a local model, or that need the web |
| `chatgpt` | ChatGPT Project | specs, research, docs drafts (`scout` tasks); Johannes commits the result |
| `local` | Aider + local model, LLearner by default, GamePC when on | routine work a test can verify |
| `local-llearner` / `local-gamepc` | pinned to one machine | when a task needs that machine |
| `johannes` | the owner | decisions, hardware tests, merges, releases |

`executor: auto` lets the coordinator pick: a local model for a small task, else the project's agent.
A named `executor` is a starting point. `pcoord divide lahems2` on the coordinator proposes the cheapest agent
that can do each open task, and applies it with `--apply`. To keep work local, list few files: a task that
touches one panel fits a local model, one that touches two panels doesn't. Live Mode code and settings
migrations get `only: claude`.

## Tools

```bash
python scripts/tasks.py list --status ready
python scripts/tasks.py next --executor local     # what the coordinator runs next
python scripts/tasks.py pack T-013 > T-013.pack.md # one-file prompt for ChatGPT or a local model
python scripts/tasks.py set-status T-013 review
python scripts/tasks.py log T-013 "local-llearner: tests pass, PR opened"
python scripts/tasks.py check                      # CI runs this
```

A pack holds AGENTS.md, the task, its CONTEXT.md sections and its files, cut to
`--budget` tokens (default 12,000; use `--budget 6000` for small local contexts).

For ChatGPT: keep `AGENTS.md`, `docs/ARCHITECTURE.md` and `docs/CONTEXT.md` as
project files, and upload the pack for a task. Its answer becomes a file in the
repo (a spec in `docs/specs/`, a brand profile, or a patch) that you commit on the
task branch.

## Checking the whole project

Run a check task (such as T-034) after each phase, or whenever you want to know where the project
stands. Its PR holds a report and draft tasks (`backlog`). Delete the drafts you don't want, then
merge. For the next check, copy the task file to a new number. Its goal and steps fit any project;
only the test-run command and the plan it names belong to LAHEMS2.

## Numbering

T-001 to T-009 phase 0, T-010 to T-029 phase 1, T-030 to T-039 phase 2,
T-040 to T-059 phase 3, T-060 onward phase 4. New tasks take the next free
number in their phase's range.
