"""Smoke tests for the schema definitions."""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from bmad_engine.db import models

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


def test_metadata_registers_all_seventeen_tables() -> None:
    assert set(models.Base.metadata.tables.keys()) == EXPECTED_TABLES
    assert len(EXPECTED_TABLES) == 17


async def test_schema_creates_in_sqlite(memory_engine: AsyncEngine) -> None:
    """The schema applies cleanly to a fresh SQLite database."""
    async with memory_engine.connect() as conn:
        rows = await conn.execute(
            sa.text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        )
        tables = {row[0] for row in rows.fetchall()}
    assert EXPECTED_TABLES.issubset(tables)


async def test_can_insert_and_read_project(memory_session: AsyncSession) -> None:
    project = models.Project(
        name="test-project",
        description="A scratch project",
        bmad_skills_root="/tmp/x/.claude/skills",
        bmad_meta_root="/tmp/x/_bmad",
        output_root="/tmp/x/_bmad-output",
        installed_modules=["bmm", "tea"],
        methodology_track="full",
        user_name="tester",
    )
    memory_session.add(project)
    await memory_session.commit()

    result = await memory_session.execute(sa.select(models.Project))
    fetched = result.scalar_one()
    assert fetched.name == "test-project"
    assert fetched.installed_modules == ["bmm", "tea"]
    assert fetched.phase == "analysis"
    assert fetched.communication_language == "English"
    assert fetched.created_at is not None


async def test_planning_document_unique_constraint(
    memory_session: AsyncSession,
) -> None:
    """(project_id, doc_type, version) is unique."""
    project = models.Project(
        name="p",
        bmad_skills_root="/x/.claude/skills",
        bmad_meta_root="/x/_bmad",
        output_root="/x/_bmad-output",
        installed_modules=["bmm"],
        methodology_track="full",
        user_name="tester",
    )
    memory_session.add(project)
    await memory_session.flush()

    memory_session.add(
        models.PlanningDocument(
            project_id=project.id,
            doc_type="prd",
            content="v1",
            version=1,
        )
    )
    await memory_session.commit()

    memory_session.add(
        models.PlanningDocument(
            project_id=project.id,
            doc_type="prd",
            content="dup",
            version=1,
        )
    )
    import pytest

    with pytest.raises(sa.exc.IntegrityError):
        await memory_session.commit()
    await memory_session.rollback()


def test_no_tenant_columns_anywhere() -> None:
    """Architectural guard: this layer is single-user, so no tenancy columns."""
    forbidden = {"tenant_id", "org_id", "organization_id", "user_id"}
    for table in models.Base.metadata.tables.values():
        leaked = forbidden.intersection(c.name for c in table.columns)
        assert not leaked, f"{table.name} carries forbidden column(s): {leaked}"
