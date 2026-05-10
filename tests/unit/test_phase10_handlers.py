"""Tests for Phase 10: Elicitation, Brainstorm, PartyMode, Sprint, CorrectCourse handlers."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bmad_engine.orchestrator.handlers.sprint import (
    _parse_sprint_name,
    _parse_story_slugs,
)


# ---------------------------------------------------------------------------
# Sprint parser helpers
# ---------------------------------------------------------------------------


def test_parse_sprint_name_from_header():
    response = "## Sprint 1: Foundation\n\nSome content."
    assert _parse_sprint_name(response) == "Foundation"


def test_parse_sprint_name_fallback():
    response = "No sprint header here."
    assert _parse_sprint_name(response) == "Sprint 1"


def test_parse_sprint_name_hash1():
    response = "# Sprint 2: Build Phase\n\nContent."
    assert _parse_sprint_name(response) == "Build Phase"


def test_parse_story_slugs_basic():
    response = "## Stories\n\n- user-auth-registration\n- user-auth-login\n- dashboard-view-summary\n"
    slugs = _parse_story_slugs(response)
    assert "user-auth-registration" in slugs
    assert "user-auth-login" in slugs
    assert "dashboard-view-summary" in slugs


def test_parse_story_slugs_empty():
    response = "No story slugs here."
    assert _parse_story_slugs(response) == []


def test_parse_story_slugs_ignores_short():
    # Slugs must be at least 3 chars after the first letter
    response = "- ab\n- user-story-one\n"
    slugs = _parse_story_slugs(response)
    assert "user-story-one" in slugs
    assert "ab" not in slugs


# ---------------------------------------------------------------------------
# Shared fixtures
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
    row.id = "proj-p10"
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
    s.id = "sess-p10"
    s.project_id = "proj-p10"
    s.skill_name = skill_name
    s.skill_kind = "stage_workflow"
    s.current_step_id = None
    s.current_stage_id = None
    s.status = "active"
    s.resolved_customization = {}
    s.target_artifact_type = None
    s.target_artifact_id = None
    return s


def _make_token_gen(text: str):
    async def token_gen(messages, **kwargs):
        yield text
    return token_gen


# ---------------------------------------------------------------------------
# ElicitationHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_elicitation_handler_creates_run(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.elicitation import ElicitationHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-advanced-elicitation")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-advanced-elicitation")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    mock_llm = MagicMock()
    mock_llm.stream = _make_token_gen("## Elicitation Output\n\nHere are key questions...")

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.elicitation.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.elicitation.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.elicitation.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.orchestrator.handlers.elicitation.ElicitationRunRepository") as MockERR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr
        mock_dr = MagicMock(); mock_dr.get = AsyncMock(return_value=None)
        MockPDR.return_value = mock_dr

        mock_run = MagicMock(); mock_run.id = "run-001"
        mock_err = MagicMock()
        mock_err.create = AsyncMock(return_value=mock_run)
        mock_err.mark_complete = AsyncMock()
        MockERR.return_value = mock_err

        handler = ElicitationHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, "Elicit requirements for the PRD", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    assert any(isinstance(e, ArtifactCreated) for e in events)
    assert any(isinstance(e, SkillComplete) for e in events)
    complete = next(e for e in events if isinstance(e, SkillComplete))
    assert complete.artifacts[0]["type"] == "elicitation-run"


# ---------------------------------------------------------------------------
# BrainstormHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_brainstorm_handler_creates_session(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.brainstorm import BrainstormHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-brainstorming")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-brainstorming")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    mock_llm = MagicMock()
    mock_llm.stream = _make_token_gen(
        "Brainstorming ideas:\n- Idea one\n- Idea two\n- Idea three\n"
    )

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.brainstorm.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.brainstorm.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.brainstorm.BrainstormSessionRepository") as MockBSR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_bs = MagicMock(); mock_bs.id = "bs-001"
        mock_bsr = MagicMock()
        mock_bsr.create = AsyncMock(return_value=mock_bs)
        mock_bsr.mark_complete = AsyncMock()
        MockBSR.return_value = mock_bsr

        handler = BrainstormHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, "Brainstorm monetization ideas", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    assert any(isinstance(e, ArtifactCreated) for e in events)
    assert any(isinstance(e, SkillComplete) for e in events)
    _, kwargs = mock_bsr.create.call_args
    assert kwargs["topic"] == "Brainstorm monetization ideas"
    assert len(kwargs["prioritized_ideas"]) == 3


# ---------------------------------------------------------------------------
# PartyModeHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_party_mode_handler_creates_brainstorm(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.party_mode import PartyModeHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-party-mode")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-party-mode")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    call_count = [0]
    async def multi_stream(messages, **kwargs):
        call_count[0] += 1
        yield f"Perspective {call_count[0]} response."

    mock_llm = MagicMock()
    mock_llm.stream = multi_stream

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.party_mode.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.party_mode.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.party_mode.BrainstormSessionRepository") as MockBSR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_bs = MagicMock(); mock_bs.id = "bs-party-001"
        mock_bsr = MagicMock()
        mock_bsr.create = AsyncMock(return_value=mock_bs)
        mock_bsr.mark_complete = AsyncMock()
        MockBSR.return_value = mock_bsr

        handler = PartyModeHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, "Review the PRD from multiple angles", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    assert any(isinstance(e, ArtifactCreated) for e in events)
    assert any(isinstance(e, SkillComplete) for e in events)
    # LLM called at least once (synthesis) + 3 parallel personas
    assert call_count[0] >= 1


# ---------------------------------------------------------------------------
# SprintHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sprint_handler_creates_sprint(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.sprint import SprintHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-sprint-planning")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-sprint-planning")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    sprint_response = (
        "## Sprint 1: Authentication\n\n"
        "This sprint focuses on delivering the core authentication flows, enabling "
        "users to register, log in, and manage their sessions securely. All stories "
        "in this sprint have been estimated and are ready for implementation.\n\n"
        "### Goals\n\n"
        "- Deliver user registration and login flows end-to-end\n"
        "- Integrate with the JWT token service\n"
        "- Ensure all acceptance criteria are met with automated tests\n\n"
        "### Stories\n\n"
        "- user-auth-user-registration\n"
        "- user-auth-user-login\n"
    )

    mock_llm = MagicMock()
    mock_llm.stream = _make_token_gen(sprint_response)

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.sprint.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.sprint.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.sprint.SprintRepository") as MockSpR,
        patch("bmad_engine.orchestrator.handlers.sprint.SprintStoryRepository") as MockSsR,
        patch("bmad_engine.orchestrator.handlers.sprint.StoryRepository") as MockStR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_sprint = MagicMock(); mock_sprint.id = "sprint-001"
        mock_spr = MagicMock()
        mock_spr.create = AsyncMock(return_value=mock_sprint)
        mock_spr.next_sequence = AsyncMock(return_value=1)
        MockSpR.return_value = mock_spr

        mock_ssr = MagicMock(); mock_ssr.add = AsyncMock(return_value=MagicMock())
        MockSsR.return_value = mock_ssr

        story1 = MagicMock(); story1.id = "s1"; story1.slug = "user-auth-user-registration"; story1.status = "draft"; story1.title = "Registration"
        story2 = MagicMock(); story2.id = "s2"; story2.slug = "user-auth-user-login"; story2.status = "draft"; story2.title = "Login"
        mock_story_r = MagicMock()
        mock_story_r.list_for_project = AsyncMock(return_value=[story1, story2])
        MockStR.return_value = mock_story_r

        handler = SprintHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, None, asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    assert any(isinstance(e, ArtifactCreated) for e in events)
    sprint_events = [e for e in events if isinstance(e, ArtifactCreated) and e.artifact_type == "sprint"]
    assert len(sprint_events) == 1

    _, kwargs = mock_spr.create.call_args
    assert kwargs["name"] == "Authentication"
    assert kwargs["sequence"] == 1

    # Both stories were matched by slug and added
    assert mock_ssr.add.call_count == 2

    complete = next(e for e in events if isinstance(e, SkillComplete))
    assert complete.artifacts[0]["type"] == "sprint"


# ---------------------------------------------------------------------------
# CorrectCourseHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_correct_course_handler_creates_findings(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.correct_course import CorrectCourseHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-correct-course")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-correct-course")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    response = (
        "## Finding 1: [HIGH] Scope creep detected\n"
        "The PRD has expanded beyond original brief.\n\n"
        "## Finding 2: [MEDIUM] Missing acceptance criteria\n"
        "Several stories lack AC.\n"
    )

    mock_llm = MagicMock()
    mock_llm.stream = _make_token_gen(response)

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.correct_course.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.correct_course.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.correct_course.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.orchestrator.handlers.correct_course.ReviewFindingRepository") as MockFR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr
        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr
        mock_dr = MagicMock(); mock_dr.list_for_project = AsyncMock(return_value=[])
        MockPDR.return_value = mock_dr

        finding_counter = [0]
        async def make_finding(**kwargs):
            finding_counter[0] += 1
            m = MagicMock(); m.id = f"f-{finding_counter[0]}"
            return m
        mock_fr = MagicMock(); mock_fr.add = AsyncMock(side_effect=make_finding)
        MockFR.return_value = mock_fr

        handler = CorrectCourseHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, None, asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    finding_events = [e for e in events if isinstance(e, ArtifactCreated) and e.artifact_type == "finding"]
    assert len(finding_events) == 2
    assert any(isinstance(e, SkillComplete) for e in events)
