# AGENTS.md: rules for every agent working on LAHEMS2

These rules apply to Claude Code, Codex, ChatGPT, Aider with local models, and
humans. Codex reads this file automatically; Claude reads it through `CLAUDE.md`;
Aider loads it through `.aider.conf.yml`. Keep it short: every agent pays for it
in tokens.

## 1. The repo in two lines

LAHEMS2 is a Home Assistant custom integration (`custom_components/lahems2`,
domain `lahems2`) that plans heating, batteries and EV use. Read
`docs/ARCHITECTURE.md` for the big picture and only the `docs/CONTEXT.md`
sections your task names. Do not read or summarise the whole repo.

## 2. Branches and releases

- `main` = what the owner last merged from `next`; stable releases are tagged here. Never push to it.
- `next` = development and betas; all task work lands here first. Never push to it directly.
- One task = one branch = one PR into `next`. Branch name:
  `task/T-0xx-<executor>`, e.g. `task/T-013-local`. Start it from the latest `next`.
- Only the owner (Johannes) merges and releases. Never tag, release, or bump
  `manifest.json` `version` unless the task says so.

## 3. Working on a task

1. Your task is `tasks/T-0xx-*.md`. Its header lists `files` you may edit,
   `new_files` you may create, and `context` sections to read.
2. Set `status: in-progress` (`python scripts/tasks.py set-status T-0xx in-progress`).
3. Make the smallest change that meets **Acceptance**. Add or update tests for
   every behaviour change.
4. Run the acceptance command and the full test suite (section 4). Both must pass.
5. Append one line to the task's `## Log`: what you did, and the result.
6. Set `status: review`, commit, push, open the PR into `next`.

**Stop and escalate** instead of guessing when: you need to edit a file not
listed; the acceptance command still fails after 2 attempts; the task is unclear;
or the change touches Live Mode command code and you are not `claude`. Then set
`status: escalate`, paste the failing command and the last 30 lines of its
output into `## Log`, commit that, and stop. The coordinator
hands it to the next agent; Live Mode work goes to Claude.

Task shapes: `ship` ends in a PR with code; `scout` ends in a report or spec file
(the task names it), no code changes.

## 4. Commands

```bash
uv venv -p 3.14 .venv && . .venv/bin/activate && uv pip install -r requirements-test.txt
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"   # all tests
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['tests/test_model.py','-q']))"
python scripts/tasks.py check            # task files valid
```

Plain `pytest` fails: `import homeassistant` must come first. hassfest and the
HACS check run in CI only.

## 5. Code rules

- Python 3.14, Home Assistant 2026.11.1 APIs. Async code; no blocking I/O in the
  event loop (use `hass.async_add_executor_job` or the recorder executor).
- Do not invent HA APIs. Check the installed package first:
  `grep -rn "def name" .venv/lib/python3.14/site-packages/homeassistant/...`.
- No new Python requirements in `manifest.json` unless the task says so.
- No entity ids of a real installation in code (`sensor.ecoflow_...` etc.):
  inputs come from the profile (`bindings`, `batteries`) or HA Energy settings.
- User-visible text in the config flow and entities goes through
  `translations/en.json`. Entity names in sentence case.
- Frontend: plain web components, `createElement` and `textContent`, never
  `innerHTML` with data, no third-party scripts, colours from CSS variables.
- Keep diffs small and on topic. Do not reformat, rename or reorder code you were
  not asked to touch. Match the surrounding style.
- Update `docs/CONTEXT.md` in the same PR when you change what a section says.
- Add a line under `## [Unreleased]` in `CHANGELOG.md` for user-visible changes.

## 6. Safety: Live Mode

Shadow Mode is the default and must stay read-only. Code that can command a
device (`battery_control.py`, `fleet_dispatch.py`, any new service call to a
device) only runs in Live Mode, only for admins, under the shared lock, and with
fresh inputs. Never weaken `require_admin`, `live_mode_enabled`, the lock, the
fleet lease or the request-id check. Only `claude` tasks change this code, and
Johannes tests it on real hardware before release.

## 7. Secrets and privacy

Never commit tokens, passwords, `.env` files, LAN IP addresses, host names,
Signal numbers or personal entity ids. The test Home Assistant token lives only
in the coordinator's `.env` outside this repo. Test fixtures use made-up entity
ids (`sensor.grid_power`, `climate.heat_pump`).

## 8. Commits and PRs

- Commit message: `T-0xx: <what changed>` (imperative, under 72 characters).
- PR title: `T-0xx: <task title>`; base `next`; fill in `.github/pull_request_template.md`.
- One task per PR. Do not include unrelated fixes; describe them under "Follow-up" in the
  PR description instead. Do not add a task file unless your task asks for one: agents
  working at the same time pick the same free id, and that breaks `next`.
