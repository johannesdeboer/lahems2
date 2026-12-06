"""Check the agent task files and the release helper (scripts/)."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f"lahems2_scripts_{name}", ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"lahems2_scripts_{name}"] = module
    spec.loader.exec_module(module)
    return module


tasks = _load("tasks")
release_notes = _load("release_notes")


def test_every_task_file_is_valid():
    loaded = tasks.load()
    known = {task.id for task in loaded}
    assert loaded
    assert len(known) == len(loaded), "duplicate task ids"
    assert {task.path.name: tasks.validate(task, known) for task in loaded} == {
        task.path.name: [] for task in loaded
    }


def test_template_parses_with_every_key():
    template = tasks.parse(ROOT / "tasks" / "TEMPLATE.md")
    assert set(tasks.REQUIRED) <= template.meta.keys()
    assert template.meta["files"] == []


def test_parse_reads_lists_numbers_and_comments(tmp_path):
    path = tmp_path / "T-999-x.md"
    path.write_text(
        "---\nid: T-999\nphase: 2   # a comment\nfiles: [a.py, 'b.py']\n---\n## Goal\n", encoding="utf-8"
    )
    task = tasks.parse(path)
    assert task.meta == {"id": "T-999", "phase": 2, "files": ["a.py", "b.py"]}


def test_validate_reports_bad_values(tmp_path):
    path = tmp_path / "T-998-bad.md"
    path.write_text(
        "---\nid: T-998\ntitle: x\nexecutor: robot\nsize: XL\nphase: one\nstatus: ready\nshape: ship\n"
        "files: [no/such/file.py]\ndepends_on: [T-000]\n---\n## Goal\n",
        encoding="utf-8",
    )
    errors = " | ".join(tasks.validate(tasks.parse(path), {"T-998"}))
    for expected in ("executor 'robot'", "size 'XL'", "phase must be a number",
                     "no/such/file.py", "depends_on T-000", "missing section '## Log'"):
        assert expected in errors


def test_local_queue_starts_with_phase_zero():
    ready = tasks.ready_tasks("local")
    assert ready, "the local queue has no ready task"
    assert all(str(t.meta["executor"]).startswith("local") for t in ready)
    assert ready[0].meta["phase"] == min(t.meta["phase"] for t in ready)


def test_pack_respects_budget_and_includes_context():
    task = next(t for t in tasks.load() if t.id == "T-010")
    small = tasks.pack(task, budget_tokens=4000)
    large = tasks.pack(task, budget_tokens=40000)
    assert "# Task pack T-010" in small and "# Context: Frontend panels" in small
    assert "cut at line" in small
    assert len(small) < len(large)


def test_set_status_and_log_edit_only_their_lines(tmp_path):
    path = tmp_path / "T-997-x.md"
    path.write_text("---\nid: T-997\nstatus: ready\n---\n## Log\n", encoding="utf-8")
    task = tasks.parse(path)
    tasks.set_status(task, "review")
    tasks.append_log(task, "done")
    text = path.read_text(encoding="utf-8")
    assert "status: review" in text and text.rstrip().endswith(": done")
    with pytest.raises(SystemExit):
        tasks.set_status(task, "finished")


def test_release_rules():
    assert release_notes.is_prerelease("0.5.0-beta.1")
    assert not release_notes.is_prerelease("1.0.0")
    with pytest.raises(ValueError):
        release_notes.is_prerelease("0.5.0b1")
    text = "# Changelog\n\n## [Unreleased]\n\n## [0.5.0-beta.1] - 2026-12\n\n- One\n\n## [0.4.0]\n\nOld\n"
    assert release_notes.changelog_section("0.5.0-beta.1", text) == "- One\n"
    with pytest.raises(ValueError):
        release_notes.changelog_section("0.5.0-beta.2", text)


def test_manifest_version_has_a_changelog_section():
    version = release_notes.manifest_version()
    release_notes.is_prerelease(version)
    release_notes.changelog_section(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
