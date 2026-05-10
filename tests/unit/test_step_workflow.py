"""Tests for step-based workflow: parse_step_output and StepBasedWorkflowHandler."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bmad_engine.orchestrator.parser import ParsedOutput, parse_step_output


# ---------------------------------------------------------------------------
# parse_step_output
# ---------------------------------------------------------------------------


def test_step_output_document_section_plain():
    response = "Here is section one of the PRD with lots of content."
    result = parse_step_output(response)
    assert result.kind == "document_section"
    assert result.content == response
    assert result.has_menu is False


def test_step_output_skill_complete():
    response = "The document is finalized.\n\nSKILL COMPLETE"
    result = parse_step_output(response)
    assert result.kind == "skill_complete"


def test_step_output_workflow_complete():
    result = parse_step_output("WORKFLOW COMPLETE")
    assert result.kind == "skill_complete"


def test_step_output_halt():
    response = "Please tell me about your project. STOP AND WAIT FOR USER INPUT"
    result = parse_step_output(response)
    assert result.kind == "user_input_required"


def test_step_output_halt_wait_for_input():
    response = "What is the target market? wait for input"
    result = parse_step_output(response)
    assert result.kind == "user_input_required"


def test_step_output_pure_menu_short_content():
    # Only a menu with no substantial leading text
    response = "[A] Advanced Elicitation\n[P] Party Mode\n[C] Continue"
    result = parse_step_output(response)
    assert result.kind == "menu"
    assert result.has_menu is True
    assert len(result.menu) == 3


def test_step_output_document_with_trailing_menu():
    # Long document section followed by menu
    content = "A" * 200  # well above threshold
    menu_text = "\n\n[A] Advanced Elicitation\n[P] Party Mode\n[C] Continue"
    response = content + menu_text
    result = parse_step_output(response)
    assert result.kind == "document_section"
    assert result.has_menu is True
    assert result.content == content.strip()
    assert len(result.menu) == 3


def test_step_output_document_just_below_threshold():
    # Short leading content — should be treated as pure menu
    content = "Short intro."  # well below 150-char threshold
    menu_text = "\n[A] Choice A\n[B] Choice B"
    response = content + menu_text
    result = parse_step_output(response)
    assert result.kind == "menu"
    assert result.has_menu is True


def test_step_output_returns_full_response_when_no_menu():
    response = "## Section 2\n\nDetailed content about the PRD here.\n" * 5
    result = parse_step_output(response)
    assert result.kind == "document_section"
    assert result.content == response


# ---------------------------------------------------------------------------
# StepBasedWorkflowHandler — integration with mocked LLM
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_step_skill(tmp_path):
    """Minimal bmad-create-prd skill tree for handler tests."""
    skills = tmp_path / "skills"
    skill_dir = skills / "bmad-create-prd"
    steps_dir = skill_dir / "steps-c"
    steps_dir.mkdir(parents=True)

    (skill_dir / "SKILL.md").write_text(
        "---\nname: bmad-create-prd\ndescription: Create PRD\n---\n\n"
        "# Product Requirements Document Workflow\n"
        "Execute each step in sequence.\n"
    )
    (skill_dir / "customize.toml").write_text('[workflow]\nmode = "interactive"\n')
    (steps_dir / "step-01-init.md").write_text("# Step 1: Init\nCollect basic requirements.")
    (steps_dir / "step-02-draft.md").write_text("# Step 2: Draft\nWrite the PRD draft.")

    meta = tmp_path / "meta"
    (meta / "bmm").mkdir(parents=True)
    (meta / "bmm" / "config.yaml").write_text(
        f"user_name: TestUser\nproject_name: test\n"
        f"planning_artifacts: {str(tmp_path / 'out' / 'planning')}\n"
    )
    return tmp_path, skills, meta


@pytest.fixture
def fake_project_row(fake_step_skill):
    root, skills, meta = fake_step_skill
    row = MagicMock()
    row.id = "proj-002"
    row.name = "test-project"
    row.user_name = "TestUser"
    row.user_skill_level = "intermediate"
    row.communication_language = "English"
    row.document_output_language = "English"
    row.bmad_skills_root = str(skills)
    row.bmad_meta_root = str(meta)
    return row, root, skills, meta


@pytest.mark.asyncio
async def test_handler_runs_two_steps_and_completes(fake_project_row):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.db.models import SkillSession as SkillSessionRow
    from bmad_engine.orchestrator.handlers.step_workflow import StepBasedWorkflowHandler

    row, root, skills, meta = fake_project_row

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    call_count = 0

    async def token_gen(messages, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count >= 2:
            for tok in ["Final draft.\n\n", "SKILL", " ", "COMPLETE"]:
                yield tok
        else:
            for tok in ["Step", " ", "1", " ", "complete."]:
                yield tok

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    session_row = MagicMock(spec=SkillSessionRow)
    session_row.id = "sess-002"
    session_row.project_id = "proj-002"
    session_row.skill_name = "bmad-create-prd"
    session_row.skill_kind = "step_workflow"
    session_row.current_step_id = None
    session_row.status = "active"
    session_row.resolved_customization = {}
    session_row.target_artifact_type = None
    session_row.target_artifact_id = None

    input_queue: asyncio.Queue = asyncio.Queue()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.step_workflow.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.step_workflow.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.step_workflow.PlanningDocumentRepository") as MockPDR,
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
        mock_doc.id = "doc-002"
        mock_doc.status = "pending"
        mock_dr.get = AsyncMock(return_value=None)
        mock_dr.create = AsyncMock(return_value=mock_doc)
        mock_dr.update_content = AsyncMock()
        mock_dr.mark_complete = AsyncMock()
        MockPDR.return_value = mock_dr

        handler = StepBasedWorkflowHandler(
            db_session=db,
            files=files,
            manifest=manifest,
            llm=mock_llm,
            project_row=row,
        )

        async for event in handler.run(session_row, "Build a fitness app", input_queue):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, DocStreamToken, SkillComplete

    event_kinds = [type(e).__name__ for e in events]
    assert "DocStreamToken" in event_kinds
    assert "ArtifactCreated" in event_kinds
    assert "SkillComplete" in event_kinds


@pytest.mark.asyncio
async def test_handler_step_menu_choice_c_advances(fake_project_row):
    """[C] choice should advance to next step without invoking sub-skills."""
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.db.models import SkillSession as SkillSessionRow
    from bmad_engine.orchestrator.handlers.step_workflow import StepBasedWorkflowHandler

    row, root, skills, meta = fake_project_row
    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    # First step produces doc+menu, second step completes
    call_count = 0

    async def token_gen(messages, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # Long section + menu
            content = "Requirements gathered successfully. " * 6  # > 150 chars
            menu = "\n[A] Advanced Elicitation\n[P] Party Mode\n[C] Continue"
            for tok in [content + menu]:
                yield tok
        else:
            for tok in ["SKILL COMPLETE"]:
                yield tok

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    session_row = MagicMock(spec=SkillSessionRow)
    session_row.id = "sess-003"
    session_row.project_id = "proj-002"
    session_row.skill_name = "bmad-create-prd"
    session_row.skill_kind = "step_workflow"
    session_row.current_step_id = None
    session_row.status = "active"
    session_row.resolved_customization = {}
    session_row.target_artifact_type = None
    session_row.target_artifact_id = None

    input_queue: asyncio.Queue = asyncio.Queue()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.step_workflow.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.step_workflow.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.step_workflow.PlanningDocumentRepository") as MockPDR,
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
        mock_doc.id = "doc-003"
        mock_doc.status = "pending"
        mock_dr.get = AsyncMock(return_value=None)
        mock_dr.create = AsyncMock(return_value=mock_doc)
        mock_dr.update_content = AsyncMock()
        mock_dr.mark_complete = AsyncMock()
        MockPDR.return_value = mock_dr

        handler = StepBasedWorkflowHandler(
            db_session=db,
            files=files,
            manifest=manifest,
            llm=mock_llm,
            project_row=row,
        )

        # Prime the input queue with [C] before running
        await input_queue.put("C")

        async for event in handler.run(session_row, None, input_queue):
            events.append(event)

    from bmad_engine.events import MenuPresented, SkillComplete

    event_kinds = [type(e).__name__ for e in events]
    assert "MenuPresented" in event_kinds
    assert "SkillComplete" in event_kinds
    # No SubSkillInvoked since [C] was chosen
    assert "SubSkillInvoked" not in event_kinds


@pytest.mark.asyncio
async def test_handler_step_menu_choice_a_emits_subskill(fake_project_row):
    """[A] choice should emit SubSkillInvoked for bmad-advanced-elicitation."""
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.db.models import SkillSession as SkillSessionRow
    from bmad_engine.orchestrator.handlers.step_workflow import StepBasedWorkflowHandler

    row, root, skills, meta = fake_project_row
    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    call_count = 0

    async def token_gen(messages, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            content = "Step one content. " * 10
            menu = "\n[A] Advanced Elicitation\n[P] Party Mode\n[C] Continue"
            yield content + menu
        else:
            yield "SKILL COMPLETE"

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    session_row = MagicMock(spec=SkillSessionRow)
    session_row.id = "sess-004"
    session_row.project_id = "proj-002"
    session_row.skill_name = "bmad-create-prd"
    session_row.skill_kind = "step_workflow"
    session_row.current_step_id = None
    session_row.status = "active"
    session_row.resolved_customization = {}
    session_row.target_artifact_type = None
    session_row.target_artifact_id = None

    input_queue: asyncio.Queue = asyncio.Queue()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.step_workflow.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.step_workflow.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.step_workflow.PlanningDocumentRepository") as MockPDR,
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
        mock_doc.id = "doc-004"
        mock_doc.status = "pending"
        mock_dr.get = AsyncMock(return_value=None)
        mock_dr.create = AsyncMock(return_value=mock_doc)
        mock_dr.update_content = AsyncMock()
        mock_dr.mark_complete = AsyncMock()
        MockPDR.return_value = mock_dr

        handler = StepBasedWorkflowHandler(
            db_session=db,
            files=files,
            manifest=manifest,
            llm=mock_llm,
            project_row=row,
        )

        await input_queue.put("A")

        async for event in handler.run(session_row, None, input_queue):
            events.append(event)

    from bmad_engine.events import SkillComplete, SubSkillInvoked

    event_kinds = [type(e).__name__ for e in events]
    assert "SubSkillInvoked" in event_kinds
    assert "SkillComplete" in event_kinds

    sub_invoked = next(e for e in events if isinstance(e, SubSkillInvoked))
    assert sub_invoked.sub_skill_name == "bmad-advanced-elicitation"
