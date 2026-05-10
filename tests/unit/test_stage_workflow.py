"""Tests for stage-based workflow: stage parsing, sub-agent runner, handler."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bmad_engine.orchestrator.parser import (
    StageInfo,
    _extract_sub_agent_list,
    parse_stages_from_skill_md,
)


# ---------------------------------------------------------------------------
# parse_stages_from_skill_md
# ---------------------------------------------------------------------------

def test_parse_stages_table_basic():
    body = (
        "## Stages\n\n"
        "| Stage | Prompt |\n"
        "|-------|--------|\n"
        "| Understand Intent | SKILL.md |\n"
        "| Contextual Discovery | contextual-discovery.md |\n"
        "| Guided Elicitation | guided-elicitation.md |\n"
    )
    stages = parse_stages_from_skill_md(body, [])
    assert len(stages) == 3
    assert stages[0].id == "SKILL.md"
    assert stages[1].id == "contextual-discovery.md"
    assert stages[2].prompt_file == "guided-elicitation.md"


def test_parse_stages_strips_prompts_prefix():
    body = (
        "| Stage 1 | SKILL.md |\n"
        "| Stage 2 | prompts/contextual-discovery.md |\n"
        "| Stage 3 | prompts/finalize.md |\n"
    )
    stages = parse_stages_from_skill_md(body, [])
    assert stages[1].id == "contextual-discovery.md"
    assert stages[2].id == "finalize.md"


def test_parse_stages_fallback_when_no_table():
    body = "# My Workflow\n\nNo table here."
    available = ["draft-and-review.md", "contextual-discovery.md"]
    stages = parse_stages_from_skill_md(body, available)
    assert stages[0].id == "SKILL.md"
    assert stages[1].id == "contextual-discovery.md"   # sorted
    assert stages[2].id == "draft-and-review.md"


def test_parse_stages_fallback_empty_prompts():
    body = "# No table."
    stages = parse_stages_from_skill_md(body, [])
    assert len(stages) == 1
    assert stages[0].id == "SKILL.md"


def test_parse_stages_ignores_separator_rows():
    body = (
        "| Stage | File |\n"
        "|---|---|\n"
        "| Stage 1 | SKILL.md |\n"
        "| Stage 2 | discovery.md |\n"
    )
    stages = parse_stages_from_skill_md(body, [])
    assert all(s.id != "---" for s in stages)
    assert len(stages) == 2


def test_parse_stages_requires_two_or_more():
    body = "| Stage 1 | SKILL.md |\n"  # only one row
    stages = parse_stages_from_skill_md(body, ["extra.md"])
    # Should fall back since < 2 table stages found
    assert stages[0].id == "SKILL.md"


# ---------------------------------------------------------------------------
# _extract_sub_agent_list
# ---------------------------------------------------------------------------

def test_extract_subagents_invoke_pattern():
    response = "Invoke sub-agents: artifact-analyzer, web-researcher"
    result = _extract_sub_agent_list(response)
    assert result == ["artifact-analyzer.md", "web-researcher.md"]


def test_extract_subagents_delegating_pattern():
    response = "delegating to: opportunity-reviewer.md and skeptic-reviewer.md"
    result = _extract_sub_agent_list(response)
    assert "opportunity-reviewer.md" in result
    assert "skeptic-reviewer.md" in result


def test_extract_subagents_none_when_no_pattern():
    response = "Here is the product brief content."
    result = _extract_sub_agent_list(response)
    assert result is None


def test_extract_subagents_adds_md_extension():
    response = "Fan-out sub-agents: reviewer"
    result = _extract_sub_agent_list(response)
    assert result == ["reviewer.md"]


# ---------------------------------------------------------------------------
# sub_agent runner — mock LLM
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_files(tmp_path):
    skills = tmp_path / "skills"
    skill_dir = skills / "bmad-product-brief"
    agents_dir = skill_dir / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text("# Reviewer persona\nReview the work.")
    return skills


@pytest.mark.asyncio
async def test_run_sub_agent_calls_llm(fake_files):
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.bmad.variables import VariableContext
    from bmad_engine.orchestrator.handlers.sub_agent import run_sub_agent

    files = SkillLoader(fake_files)
    mock_llm = MagicMock()
    mock_llm.complete = AsyncMock(return_value="Reviewer says: looks good.")

    ctx = VariableContext()
    result = await run_sub_agent(
        "bmad-product-brief", "reviewer.md", "Context text", files, mock_llm, ctx
    )
    assert result == "Reviewer says: looks good."
    mock_llm.complete.assert_called_once()


@pytest.mark.asyncio
async def test_run_sub_agents_parallel(fake_files):
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.bmad.variables import VariableContext
    from bmad_engine.orchestrator.handlers.sub_agent import run_sub_agents_parallel

    # Add a second agent
    agents_dir = fake_files / "bmad-product-brief" / "agents"
    (agents_dir / "analyst.md").write_text("# Analyst")

    files = SkillLoader(fake_files)
    mock_llm = MagicMock()
    mock_llm.complete = AsyncMock(return_value="output")

    ctx = VariableContext()
    results = await run_sub_agents_parallel(
        "bmad-product-brief",
        ["reviewer.md", "analyst.md"],
        "some context",
        files,
        mock_llm,
        ctx,
    )
    assert len(results) == 2
    assert all(output == "output" for _, output in results)


# ---------------------------------------------------------------------------
# StageBasedWorkflowHandler — integration with mocked LLM
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_stage_skill(tmp_path):
    """Minimal bmad-product-brief skill tree for handler tests."""
    skills = tmp_path / "skills"
    skill_dir = skills / "bmad-product-brief"
    prompts_dir = skill_dir / "prompts"
    prompts_dir.mkdir(parents=True)

    (skill_dir / "SKILL.md").write_text(
        "---\nname: bmad-product-brief\ndescription: Product brief\n---\n\n"
        "| Stage | Prompt |\n"
        "|-------|--------|\n"
        "| Stage 1: Intent | SKILL.md |\n"
        "| Stage 2: Finalize | finalize.md |\n"
    )
    (skill_dir / "customize.toml").write_text('[workflow]\nmode = "interactive"\n')
    (prompts_dir / "finalize.md").write_text("# Finalize\nProduce the final brief.")

    meta = tmp_path / "meta"
    (meta / "bmm").mkdir(parents=True)
    (meta / "bmm" / "config.yaml").write_text(
        f"user_name: TestUser\nproject_name: test\n"
        f"planning_artifacts: {str(tmp_path / 'out' / 'planning')}\n"
    )
    return tmp_path, skills, meta


@pytest.fixture
def fake_project_row(fake_stage_skill):
    root, skills, meta = fake_stage_skill
    row = MagicMock()
    row.id = "proj-001"
    row.name = "test-project"
    row.user_name = "TestUser"
    row.user_skill_level = "intermediate"
    row.communication_language = "English"
    row.document_output_language = "English"
    row.bmad_skills_root = str(skills)
    row.bmad_meta_root = str(meta)
    return row, root, skills, meta


@pytest.mark.asyncio
async def test_handler_runs_two_stages_and_completes(fake_project_row):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.db.models import SkillSession as SkillSessionRow
    from bmad_engine.orchestrator.handlers.stage_workflow import StageBasedWorkflowHandler

    row, root, skills, meta = fake_project_row

    # Build a minimal async SQLAlchemy session stub
    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    # Stub repositories so add() / flush() work
    async def fake_flush():
        pass
    db.flush.side_effect = fake_flush

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    # LLM returns "SKILL COMPLETE" on the last stage call
    call_count = 0

    async def token_gen(messages, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count >= 2:
            for tok in ["SKILL", " ", "COMPLETE"]:
                yield tok
        else:
            for tok in ["Stage", " ", "1", " ", "output"]:
                yield tok

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    session_row = MagicMock(spec=SkillSessionRow)
    session_row.id = "sess-001"
    session_row.project_id = "proj-001"
    session_row.skill_name = "bmad-product-brief"
    session_row.skill_kind = "stage_workflow"
    session_row.current_stage_id = None
    session_row.status = "active"
    session_row.resolved_customization = {}
    session_row.target_artifact_type = None
    session_row.target_artifact_id = None

    input_queue: asyncio.Queue = asyncio.Queue()

    events = []
    # Patch the repositories so they don't need a real DB
    with (
        patch("bmad_engine.orchestrator.handlers.stage_workflow.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.stage_workflow.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.stage_workflow.PlanningDocumentRepository") as MockPDR,
    ):
        mock_sr = MagicMock()
        mock_sr.save = AsyncMock()
        mock_sr.mark_complete = AsyncMock()
        mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock()
        mock_tr.add = AsyncMock()
        mock_tr.list_for_session = AsyncMock(return_value=[])
        MockCTR.return_value = mock_tr

        mock_dr = MagicMock()
        mock_doc = MagicMock()
        mock_doc.id = "doc-001"
        mock_doc.status = "pending"
        mock_dr.get = AsyncMock(return_value=None)
        mock_dr.create = AsyncMock(return_value=mock_doc)
        mock_dr.update_content = AsyncMock()
        mock_dr.mark_complete = AsyncMock()
        MockPDR.return_value = mock_dr

        handler = StageBasedWorkflowHandler(
            db_session=db,
            files=files,
            manifest=manifest,
            llm=mock_llm,
            project_row=row,
        )

        async for event in handler.run(session_row, "fitness app", input_queue):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, DocStreamToken, SkillComplete

    event_kinds = [type(e).__name__ for e in events]
    assert "DocStreamToken" in event_kinds
    assert "ArtifactCreated" in event_kinds
    assert "SkillComplete" in event_kinds
