"""End-to-end smoke test for `bmad-engine init`.

Invokes the typer CLI in-process against a temp storage dir and asserts every
expected table exists in the resulting SQLite database.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from typer.testing import CliRunner

from bmad_engine.cli.main import app

EXPECTED_TABLES = {
    "projects",
    "skill_sessions",
    "conversation_turns",
    "project_contexts",
    "planning_documents",
    "planning_document_diffs",
    "epics",
    "stories",
    "tech_specs",
    "sprints",
    "sprint_stories",
    "test_architecture_documents",
    "review_findings",
    "elicitation_runs",
    "brainstorm_sessions",
    "task_runs",
    "handoff_packages",
}


def test_init_creates_db_with_all_tables(tmp_path: Path) -> None:
    runner = CliRunner()
    storage = tmp_path / "store"

    result = runner.invoke(app, ["init", "--storage-dir", str(storage)])

    assert result.exit_code == 0, result.output
    db_path = storage / "engine.db"
    assert db_path.exists()
    assert (storage / "projects").is_dir()

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    finally:
        conn.close()

    tables = {r[0] for r in rows}
    missing = EXPECTED_TABLES - tables
    assert not missing, f"Missing tables: {missing}"


def test_version_command() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip()
