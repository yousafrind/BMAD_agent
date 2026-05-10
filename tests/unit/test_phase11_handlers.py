"""Tests for Phase 11: TestArchHandler and TaskRunHandler."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bmad_engine.orchestrator.handlers.test_arch import _SKILL_TO_DOC_TYPE, _TEST_ARCH_SKILLS
from bmad_engine.orchestrator.handlers.task_run import _TASK_RUN_SKILLS


# ---------------------------------------------------------------------------
# Constant checks
# ---------------------------------------------------------------------------


def test_test_arch_skills_set():
    assert "bmad-tea" in _TEST_ARCH_SKILLS
    assert "bmad-testarch-test-design" in _TEST_ARCH_SKILLS
    assert "bmad-testarch-ci" in _TEST_ARCH_SKILLS
    assert "bmad-qa-generate-e2e-tests" in _TEST_ARCH_SKILLS


def test_skill_to_doc_type_mapping():
    assert _SKILL_TO_DOC_TYPE["bmad-tea"] == "test-strategy"
    assert _SKILL_TO_DOC_TYPE["bmad-testarch-atdd"] == "atdd-spec"
    assert _SKILL_TO_DOC_TYPE["bmad-testarch-ci"] == "ci-config"
    assert _SKILL_TO_DOC_TYPE["bmad-testarch-test-design"] == "test-design"


def test_task_run_skills_set():
    assert "bmad-shard-doc" in _TASK_RUN_SKILLS
    assert "bmad-help" in _TASK_RUN_SKILLS
    assert "bmad-editorial-review-prose" in _TASK_RUN_SKILLS
    assert "bmad-retrospective" in _TASK_RUN_SKILLS


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _make_skill_tree(tmp_path: Path, skill_name: str) -> tuple:
    skills = tmp_path / "skills"
    skill_dir = skills / skill_name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {skill_name}\ndescription: {skill_name}\n---\n\n# Instructions\n"
    )
    (skill_dir / "customize.toml").write_text('[workflow]\nmode = "interactive"\n')
    meta = tmp_path / "meta"
    (meta / "bmm").mkdir(parents=True)
    (meta / "bmm" / "config.yaml").write_text(
        f"user_name: TestUser\nproject_name: test\n"
        f"planning_artifacts: {str(tmp_path / 'out' / 'planning')}\n"
        f"implementation_artifacts: {str(tmp_path / 'out' / 'impl')}\n"
    )
    return skills, meta


def _mock_project_row(skills, meta):
    row = MagicMock()
    row.id = "proj-p11"
    row.name = "test-project"
    row.user_name = "TestUser"
    row.user_skill_level = "intermediate"
    row.communication_language = "English"
    row.document_output_language = "English"
    row.bmad_skills_root = str(skills)
    row.bmad_meta_root = str(meta)
    return row


def _mock_session_row(skill_name: str):
    from bmad_engine.db.models import SkillSession as SR
    s = MagicMock(spec=SR)
    s.id = "sess-p11"
    s.project_id = "proj-p11"
    s.skill_name = skill_name
    s.skill_kind = "stage_workflow"
    s.current_step_id = None
    s.current_stage_id = None
    s.status = "active"
    s.resolved_customization = {}
    s.target_artifact_type = None
    s.target_artifact_id = None
    return s


async def _run_handler(handler, session_row, initial_input=None):
    events = []
    async for event in handler.run(session_row, initial_input, asyncio.Queue()):
        events.append(event)
    return events


# ---------------------------------------------------------------------------
# TestArchHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_test_arch_handler_creates_doc(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.test_arch import TestArchHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-testarch-test-design")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-testarch-test-design")

    db = MagicMock(); db.flush = AsyncMock(); db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        yield "# Test Design\n\nHere is the test design document."

    mock_llm = MagicMock(); mock_llm.stream = token_gen

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    with (
        patch("bmad_engine.orchestrator.handlers.test_arch.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.test_arch.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.test_arch.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.orchestrator.handlers.test_arch.TestArchDocumentRepository") as MockTAR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr
        mock_dr = MagicMock(); mock_dr.list_for_project = AsyncMock(return_value=[])
        MockPDR.return_value = mock_dr

        mock_doc = MagicMock(); mock_doc.id = "ta-001"
        mock_tar = MagicMock(); mock_tar.create = AsyncMock(return_value=mock_doc)
        MockTAR.return_value = mock_tar

        handler = TestArchHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        events = await _run_handler(handler, session_row)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    assert any(isinstance(e, ArtifactCreated) for e in events)
    assert any(isinstance(e, SkillComplete) for e in events)

    _, kwargs = mock_tar.create.call_args
    assert kwargs["doc_type"] == "test-design"
    assert "Test Design" in kwargs["content"]

    complete = next(e for e in events if isinstance(e, SkillComplete))
    assert complete.artifacts[0]["doc_type"] == "test-design"


@pytest.mark.asyncio
async def test_test_arch_handler_tea_doc_type(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.test_arch import TestArchHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-tea")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-tea")

    db = MagicMock(); db.flush = AsyncMock(); db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        yield "# Test Strategy\n\nOverall strategy."

    mock_llm = MagicMock(); mock_llm.stream = token_gen
    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    with (
        patch("bmad_engine.orchestrator.handlers.test_arch.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.test_arch.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.test_arch.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.orchestrator.handlers.test_arch.TestArchDocumentRepository") as MockTAR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr
        mock_dr = MagicMock(); mock_dr.list_for_project = AsyncMock(return_value=[])
        MockPDR.return_value = mock_dr
        mock_doc = MagicMock(); mock_doc.id = "ta-002"
        mock_tar = MagicMock(); mock_tar.create = AsyncMock(return_value=mock_doc)
        MockTAR.return_value = mock_tar

        handler = TestArchHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        events = await _run_handler(handler, session_row)

    _, kwargs = mock_tar.create.call_args
    assert kwargs["doc_type"] == "test-strategy"


# ---------------------------------------------------------------------------
# TaskRunHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_task_run_handler_creates_task_row(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.task_run import TaskRunHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-help")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-help")

    db = MagicMock(); db.flush = AsyncMock(); db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        yield "Here is how you can use bmad-engine..."

    mock_llm = MagicMock(); mock_llm.stream = token_gen
    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.task_run.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.task_run.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.task_run.TaskRunRepository") as MockTRR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_task = MagicMock(); mock_task.id = "task-001"
        mock_trr = MagicMock(); mock_trr.create = AsyncMock(return_value=mock_task)
        MockTRR.return_value = mock_trr

        handler = TaskRunHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, "How do I create a PRD?", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import SkillComplete

    assert any(isinstance(e, SkillComplete) for e in events)

    _, kwargs = mock_trr.create.call_args
    assert kwargs["skill_name"] == "bmad-help"
    assert "How do I create a PRD?" in kwargs["input"]["prompt"]
    assert "bmad-engine" in kwargs["output"]


@pytest.mark.asyncio
async def test_task_run_handler_shard_doc(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.task_run import TaskRunHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-shard-doc")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-shard-doc")

    db = MagicMock(); db.flush = AsyncMock(); db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        yield "## Shard 1\n\nContent A\n\n## Shard 2\n\nContent B\n"

    mock_llm = MagicMock(); mock_llm.stream = token_gen
    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    with (
        patch("bmad_engine.orchestrator.handlers.task_run.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.task_run.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.task_run.TaskRunRepository") as MockTRR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr
        mock_task = MagicMock(); mock_task.id = "task-002"
        mock_trr = MagicMock(); mock_trr.create = AsyncMock(return_value=mock_task)
        MockTRR.return_value = mock_trr

        handler = TaskRunHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        events = []
        async for event in handler.run(session_row, "Shard the PRD into sections", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import SkillComplete

    assert any(isinstance(e, SkillComplete) for e in events)
    _, kwargs = mock_trr.create.call_args
    assert kwargs["skill_name"] == "bmad-shard-doc"
    assert "Shard 1" in kwargs["output"]
