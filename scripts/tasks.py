"""Read, check and pack LAHEMS2 task files (tasks/T-*.md). Standard library only.

  python scripts/tasks.py list [--status ready] [--executor local]
  python scripts/tasks.py check                 # validate every task file (CI runs this)
  python scripts/tasks.py next --executor local # first ready task whose dependencies are done
  python scripts/tasks.py pack T-012 [--budget 12000] > pack.md
  python scripts/tasks.py set-status T-012 review
  python scripts/tasks.py log T-012 "Attempt 1: pytest failed in test_x (see CI run 123)"

A pack is one Markdown file with the agent rules, the task, the CONTEXT.md sections
the task names and the files it lists, cut to a token budget. Paste it into ChatGPT,
or hand it to a local model, instead of the whole repository.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "tasks"
CONTEXT = ROOT / "docs" / "CONTEXT.md"
AGENTS = ROOT / "AGENTS.md"

EXECUTORS = ("claude", "codex", "chatgpt", "local", "local-llearner", "local-gamepc", "johannes", "auto")
STATUSES = ("backlog", "ready", "in-progress", "waiting-for-limit", "review", "escalate", "done")
SIZES = ("S", "M", "L")
SHAPES = ("ship", "scout")
REQUIRED = ("id", "title", "executor", "size", "phase", "status", "shape", "files")
SECTIONS = ("## Goal", "## Acceptance", "## Context", "## Log")
LIST_KEYS = ("files", "new_files", "depends_on", "context")
ID = re.compile(r"^T-\d{3}$")
CHARS_PER_TOKEN = 4


@dataclass
class Task:
    path: Path
    meta: dict
    body: str
    errors: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return str(self.meta.get("id", ""))

    def get_list(self, key: str) -> list[str]:
        value = self.meta.get(key, [])
        return value if isinstance(value, list) else [value]


def _value(raw: str):
    raw = raw.split(" #", 1)[0].strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [item.strip().strip("'\"") for item in raw[1:-1].split(",") if item.strip()]
    if raw.isdigit():
        return int(raw)
    return raw.strip("'\"")


def parse(path: Path) -> Task:
    """Parse the '---' front matter (flat key: value, inline [lists]) and the body."""
    text = path.read_text(encoding="utf-8")
    parts = text.split("---\n", 2)
    if not text.startswith("---\n") or len(parts) < 3:
        return Task(path, {}, text, ["missing '---' front matter"])
    meta = {}
    for line in parts[1].splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, sep, raw = line.partition(":")
            if sep:
                meta[key.strip()] = _value(raw)
    return Task(path, meta, parts[2])


def load(include_done: bool = True) -> list[Task]:
    paths = sorted(TASKS.glob("T-*.md"))
    if include_done:
        paths += sorted((TASKS / "done").glob("T-*.md"))
    return [parse(path) for path in paths]


def validate(task: Task, known_ids: set[str]) -> list[str]:
    errors = list(task.errors)
    meta = task.meta
    errors += [f"missing '{key}'" for key in REQUIRED if key not in meta]
    if task.id and not ID.match(task.id):
        errors.append(f"id {task.id!r} is not T-NNN")
    if task.id and not task.path.name.startswith(f"{task.id}-"):
        errors.append(f"file name must start with '{task.id}-'")
    for key, allowed in (("executor", EXECUTORS), ("status", STATUSES), ("size", SIZES), ("shape", SHAPES)):
        if key in meta and meta[key] not in allowed:
            errors.append(f"{key} {meta[key]!r} not in {allowed}")
    if "phase" in meta and not isinstance(meta["phase"], int):
        errors.append("phase must be a number")
    for key in LIST_KEYS:
        if key in meta and not isinstance(meta[key], list):
            errors.append(f"{key} must be an inline list like [a, b]")
    for name in task.get_list("files"):
        if not (ROOT / name).exists():
            errors.append(f"listed file {name} does not exist (new files go in new_files)")
    for dep in task.get_list("depends_on"):
        if dep not in known_ids:
            errors.append(f"depends_on {dep} is not a known task")
    headings = context_sections()
    for name in task.get_list("context"):
        if name not in headings:
            errors.append(f"context section {name!r} is not a '## ' heading in docs/CONTEXT.md")
    errors += [f"missing section '{s}'" for s in SECTIONS if not re.search(rf"^{s}\b", task.body, re.M)]
    return errors


def context_sections() -> dict[str, str]:
    """Map each '## ' heading of docs/CONTEXT.md to its text."""
    if not CONTEXT.exists():
        return {}
    sections, current = {}, None
    for line in CONTEXT.read_text(encoding="utf-8").splitlines(keepends=True):
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = line
        elif current:
            sections[current] += line
    return sections


def find(task_id: str) -> Task:
    for task in load():
        if task.id == task_id:
            return task
    raise SystemExit(f"no task {task_id}")


def executor_matches(task: Task, executor: str | None) -> bool:
    if not executor:
        return True
    value = task.meta.get("executor", "")
    # 'local' asks for the local queue: it takes local, local-llearner and local-gamepc tasks.
    return value == executor or (executor == "local" and str(value).startswith("local"))


def ready_tasks(executor: str | None = None, tasks: list[Task] | None = None) -> list[Task]:
    tasks = load() if tasks is None else tasks
    done = {t.id for t in tasks if t.meta.get("status") == "done"}
    return sorted(
        (
            t for t in tasks
            if t.meta.get("status") == "ready"
            and executor_matches(t, executor)
            and set(t.get_list("depends_on")) <= done
        ),
        key=lambda t: (t.meta.get("phase", 99), t.id),
    )


def pack(task: Task, budget_tokens: int) -> str:
    """Build a self-contained prompt, trimming source files to fit the budget."""
    budget = budget_tokens * CHARS_PER_TOKEN
    parts = [
        f"# Task pack {task.id}: {task.meta.get('title', '')}\n\n",
        "Work only on this task. Follow the rules below. Reply with a unified diff "
        "or edit the listed files directly, then run the acceptance command.\n\n",
        AGENTS.read_text(encoding="utf-8"),
        f"\n\n# Task file ({task.path.relative_to(ROOT).as_posix()})\n\n",
        task.path.read_text(encoding="utf-8"),
    ]
    sections = context_sections()
    for name in task.get_list("context"):
        parts.append(f"\n\n# Context: {name}\n\n{sections.get(name, '(missing section)')}")
    head = "".join(parts)
    files = [ROOT / name for name in task.get_list("files") if (ROOT / name).is_file()]
    remaining = budget - len(head)
    out = [head]
    for index, path in enumerate(files):
        share = max(remaining // (len(files) - index), 0)
        text = path.read_text(encoding="utf-8", errors="replace")
        fence = "```"
        rel = path.relative_to(ROOT).as_posix()
        if len(text) > share:
            cut = text[: max(share - 200, 0)]
            cut = cut[: cut.rfind("\n") + 1]
            lines = cut.count("\n")
            text = f"{cut}\n... cut at line {lines} of {text.count(chr(10))} to fit the budget; " \
                   f"ask for more of {rel} if you need it ...\n"
        block = f"\n\n# File: {rel}\n\n{fence}\n{text}{fence}\n"
        out.append(block)
        remaining -= len(block)
    return "".join(out)


def set_status(task: Task, status: str) -> None:
    if status not in STATUSES:
        raise SystemExit(f"status must be one of {STATUSES}")
    text = task.path.read_text(encoding="utf-8")
    new, count = re.subn(r"^status:[^\n]*$", f"status: {status}", text, count=1, flags=re.M)
    if not count:
        raise SystemExit(f"{task.path.name} has no status line")
    task.path.write_text(new, encoding="utf-8")


def append_log(task: Task, message: str) -> None:
    text = task.path.read_text(encoding="utf-8").rstrip("\n")
    task.path.write_text(f"{text}\n- {date.today().isoformat()}: {message}\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LAHEMS2 task files")
    sub = parser.add_subparsers(dest="command", required=True)
    lister = sub.add_parser("list")
    lister.add_argument("--status")
    lister.add_argument("--executor")
    lister.add_argument("--phase", type=int)
    sub.add_parser("check")
    nxt = sub.add_parser("next")
    nxt.add_argument("--executor")
    packer = sub.add_parser("pack")
    packer.add_argument("task_id")
    packer.add_argument("--budget", type=int, default=12000, help="approximate tokens (default 12000)")
    status = sub.add_parser("set-status")
    status.add_argument("task_id")
    status.add_argument("status")
    log = sub.add_parser("log")
    log.add_argument("task_id")
    log.add_argument("message")
    args = parser.parse_args(argv)

    if args.command == "list":
        for t in load():
            m = t.meta
            if (args.status and m.get("status") != args.status) or (args.phase is not None and m.get("phase") != args.phase):
                continue
            if executor_matches(t, args.executor):
                print(f"{t.id}  P{m.get('phase')}  {m.get('status', '?'):<17} {m.get('executor', '?'):<15} "
                      f"{m.get('size', '?')}  {m.get('title', '')}")
    elif args.command == "check":
        tasks = load()
        known = {t.id for t in tasks}
        seen, failed = set(), False
        for t in tasks:
            errors = validate(t, known)
            if t.id in seen:
                errors.append("duplicate id")
            seen.add(t.id)
            for error in errors:
                failed = True
                print(f"{t.path.relative_to(ROOT).as_posix()}: {error}")
        print(f"{len(tasks)} task files checked, {'errors found' if failed else 'all valid'}")
        return int(failed)
    elif args.command == "next":
        ready = ready_tasks(args.executor)
        if not ready:
            return 1
        print(ready[0].id)
    elif args.command == "pack":
        sys.stdout.write(pack(find(args.task_id), args.budget))
    elif args.command == "set-status":
        set_status(find(args.task_id), args.status)
    elif args.command == "log":
        append_log(find(args.task_id), args.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
