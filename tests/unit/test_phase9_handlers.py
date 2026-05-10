"""Tests for Phase 9: multi-instance parsers and Epic/Story/TechSpec handlers."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bmad_engine.orchestrator.parser import (
    _slugify,
    parse_epics_and_stories_from_response,
    parse_single_story_from_response,
    parse_tech_spec_from_response,
)
from bmad_engine.orchestrator.handlers.tech_spec import (
    _extract_intent,
    _looks_like_complete_spec,
)


# ---------------------------------------------------------------------------
# Intent extractor
# ---------------------------------------------------------------------------


def test_extract_intent_sprint_and_first_story():
    intent = _extract_intent("implement first story of sprint 1")
    assert intent["sprint_seq"] == 1
    assert intent["story_index"] == 0


def test_extract_intent_sprint_number_only():
    intent = _extract_intent("sprint 2 planning")
    assert intent["sprint_seq"] == 2
    assert "story_index" not in intent


def test_extract_intent_ordinal_sprint():
    intent = _extract_intent("stories from the second sprint")
    assert intent["sprint_seq"] == 2


def test_extract_intent_story_ordinal_no_sprint():
    intent = _extract_intent("implement the third story")
    assert intent["story_index"] == 2
    assert "sprint_seq" not in intent


def test_extract_intent_explicit_slug():
    intent = _extract_intent("spec out user-auth-registration")
    assert intent["story_slug"] == "user-auth-registration"


def test_extract_intent_empty():
    assert _extract_intent(None) == {}
    assert _extract_intent("build something cool") == {}


def test_looks_like_complete_spec_requires_three_sections():
    one_section = "## Overview\n\nSome content here.\n" * 10
    assert not _looks_like_complete_spec(one_section)


def test_looks_like_complete_spec_rejects_question_ending():
    spec = (
        "## Overview\n\nContent.\n\n"
        "## Architecture\n\nMore content here.\n\n"
        "## Endpoints\n\nEndpoints listed.\n\n"
        "What tech stack should we use?"
    )
    assert not _looks_like_complete_spec(spec)


def test_looks_like_complete_spec_passes_real_spec():
    spec = (
        "## Tech Spec: Auth Service\n\n"
        "### Overview\n\n"
        "This service handles JWT-based authentication. It issues short-lived "
        "access tokens (15 min) and long-lived refresh tokens (7 days) stored "
        "in httpOnly cookies. Passwords are hashed with bcrypt cost factor 12.\n\n"
        "### Architecture\n\n"
        "Stateless REST API. No session storage on the server side. Each request "
        "is authenticated by validating the JWT signature against the shared secret. "
        "Refresh tokens are stored in the database and can be revoked.\n\n"
        "### Endpoints\n\n"
        "- `POST /auth/register` — create account, return tokens\n"
        "- `POST /auth/login` — validate credentials, return tokens\n"
        "- `POST /auth/refresh` — exchange refresh token for new access token\n"
        "- `POST /auth/logout` — revoke refresh token\n\n"
        "### Data Model\n\n"
        "```sql\n"
        "CREATE TABLE users (\n"
        "  id UUID PRIMARY KEY,\n"
        "  email TEXT UNIQUE NOT NULL,\n"
        "  hashed_password TEXT NOT NULL,\n"
        "  created_at TIMESTAMPTZ DEFAULT NOW()\n"
        ");\n"
        "```\n"
    )
    assert _looks_like_complete_spec(spec)


# ---------------------------------------------------------------------------
# _slugify
# ---------------------------------------------------------------------------


def test_slugify_basic():
    assert _slugify("User Authentication") == "user-authentication"


def test_slugify_strips_special_chars():
    assert _slugify("Hello! World?") == "hello-world"


def test_slugify_trims_dashes():
    assert not _slugify("  ").startswith("-")


# ---------------------------------------------------------------------------
# parse_epics_and_stories_from_response
# ---------------------------------------------------------------------------

_SAMPLE_EPICS = """
## Epic 1: User Authentication
**Slug:** user-auth
Handles all user sign-in and registration flows.

### Story 1.1: User Registration
As a new user, I want to register with email/password.

**Acceptance Criteria:**
- [ ] Can register with valid email
- [ ] Password must be 8+ characters
- [ ] Duplicate emails rejected

### Story 1.2: User Login
As an existing user I want to log in.

**Acceptance Criteria:**
- [ ] Valid credentials grant access
- [ ] Invalid credentials show error

## Epic 2: Dashboard
**Slug:** dashboard
Main dashboard features.

### Story 2.1: View Summary
As a user I want to see my project summary.
"""


def test_parse_epics_and_stories_count():
    result = parse_epics_and_stories_from_response(_SAMPLE_EPICS)
    assert len(result) == 2


def test_parse_epics_titles():
    result = parse_epics_and_stories_from_response(_SAMPLE_EPICS)
    assert result[0]["title"] == "User Authentication"
    assert result[1]["title"] == "Dashboard"


def test_parse_epics_slugs():
    result = parse_epics_and_stories_from_response(_SAMPLE_EPICS)
    assert result[0]["slug"] == "user-auth"
    assert result[1]["slug"] == "dashboard"


def test_parse_stories_within_epic():
    result = parse_epics_and_stories_from_response(_SAMPLE_EPICS)
    epic1_stories = result[0]["stories"]
    assert len(epic1_stories) == 2
    assert epic1_stories[0]["title"] == "User Registration"
    assert epic1_stories[1]["title"] == "User Login"


def test_parse_acceptance_criteria():
    result = parse_epics_and_stories_from_response(_SAMPLE_EPICS)
    ac = result[0]["stories"][0]["acceptance_criteria"]
    assert len(ac) == 3
    assert any("valid email" in item["text"] for item in ac)


def test_parse_epics_fallback_no_headers():
    response = "Just some plain text with no epic headers."
    result = parse_epics_and_stories_from_response(response)
    assert len(result) == 1
    assert result[0]["title"] == "Unnamed Epic"


def test_parse_epics_generated_slug_from_title():
    body = "## Epic: Payment Processing\n\n### Story: Process Charge\nCharge the card.\n"
    result = parse_epics_and_stories_from_response(body)
    assert result[0]["slug"] == "payment-processing"


# ---------------------------------------------------------------------------
# parse_single_story_from_response
# ---------------------------------------------------------------------------


def test_parse_single_story_title():
    response = "## Story: User Registration\nAs a user...\n\n**Acceptance Criteria:**\n- [ ] Can register\n"
    result = parse_single_story_from_response(response)
    assert result["title"] == "User Registration"


def test_parse_single_story_slug():
    response = "## Story: User Registration\n**Slug:** user-registration\n"
    result = parse_single_story_from_response(response)
    assert result["slug"] == "user-registration"


def test_parse_single_story_generated_slug():
    response = "## Story: Manage Profile Settings\nContent here."
    result = parse_single_story_from_response(response)
    assert result["slug"] == "manage-profile-settings"


def test_parse_single_story_ac():
    response = "## Story: Checkout\n**Acceptance Criteria:**\n- [ ] Can checkout\n- [ ] Receipt sent\n"
    result = parse_single_story_from_response(response)
    assert len(result["acceptance_criteria"]) == 2


# ---------------------------------------------------------------------------
# parse_tech_spec_from_response
# ---------------------------------------------------------------------------


def test_parse_tech_spec_title():
    response = "# Tech Spec: Auth Service\n\n## Overview\nDetails here."
    result = parse_tech_spec_from_response(response)
    assert result["title"] == "Auth Service"


def test_parse_tech_spec_slug():
    response = "# Tech Spec: Auth Service\n**Slug:** auth-service\n"
    result = parse_tech_spec_from_response(response)
    assert result["slug"] == "auth-service"


def test_parse_tech_spec_generated_slug():
    response = "# Tech Spec: Payment Gateway Integration\n\nDetails."
    result = parse_tech_spec_from_response(response)
    assert result["slug"] == "payment-gateway-integration"


def test_parse_tech_spec_content_preserved():
    response = "# Tech Spec: Test\n\nFull content here."
    result = parse_tech_spec_from_response(response)
    assert result["content"] == response


# ---------------------------------------------------------------------------
# Handler helpers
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


def _mock_project_row(skills, meta, output_root=None):
    row = MagicMock()
    row.id = "proj-p9"
    row.name = "test-project"
    row.user_name = "TestUser"
    row.user_skill_level = "intermediate"
    row.communication_language = "English"
    row.document_output_language = "English"
    row.bmad_skills_root = str(skills)
    row.bmad_meta_root = str(meta)
    row.output_root = str(output_root) if output_root else str(skills.parent / "output")
    return row


def _mock_session_row(skill_name: str):
    from bmad_engine.db.models import SkillSession as SR
    s = MagicMock(spec=SR)
    s.id = "sess-p9"
    s.project_id = "proj-p9"
    s.skill_name = skill_name
    s.skill_kind = "stage_workflow"
    s.current_step_id = None
    s.current_stage_id = None
    s.status = "active"
    s.resolved_customization = {}
    s.target_artifact_type = None
    s.target_artifact_id = None
    return s


# ---------------------------------------------------------------------------
# EpicsAndStoriesHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_epics_and_stories_handler_creates_rows(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.epics_stories import EpicsAndStoriesHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-create-epics-and-stories")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-create-epics-and-stories")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    llm_output = _SAMPLE_EPICS  # 2 epics, 3 stories

    async def token_gen(messages, **kwargs):
        yield llm_output

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.epics_stories.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.epics_stories.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.epics_stories.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.orchestrator.handlers.epics_stories.EpicRepository") as MockER,
        patch("bmad_engine.orchestrator.handlers.epics_stories.StoryRepository") as MockSR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_dr = MagicMock(); mock_dr.list_for_project = AsyncMock(return_value=[])
        MockPDR.return_value = mock_dr

        epic_call_counter = [0]
        async def make_epic(**kwargs):
            epic_call_counter[0] += 1
            m = MagicMock(); m.id = f"epic-{epic_call_counter[0]}"
            return m
        mock_er = MagicMock()
        mock_er.create = AsyncMock(side_effect=make_epic)
        mock_er.next_sequence = AsyncMock(return_value=1)
        MockER.return_value = mock_er

        story_call_counter = [0]
        async def make_story(**kwargs):
            story_call_counter[0] += 1
            m = MagicMock(); m.id = f"story-{story_call_counter[0]}"
            return m
        mock_story_r = MagicMock()
        mock_story_r.create = AsyncMock(side_effect=make_story)
        mock_story_r.next_sequence = AsyncMock(return_value=1)
        MockSR.return_value = mock_story_r

        handler = EpicsAndStoriesHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, None, asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    artifact_events = [e for e in events if isinstance(e, ArtifactCreated)]
    epic_events = [e for e in artifact_events if e.artifact_type == "epic"]
    story_events = [e for e in artifact_events if e.artifact_type == "story"]

    assert len(epic_events) == 2
    assert len(story_events) == 3  # 2 in epic1, 1 in epic2
    assert any(isinstance(e, SkillComplete) for e in events)


# ---------------------------------------------------------------------------
# TechSpecHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tech_spec_handler_creates_row(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.tech_spec import TechSpecHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-quick-dev")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-quick-dev")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        yield (
            "## Tech Spec: Auth Service\n\n"
            "### Overview\n\n"
            "This document describes the implementation of the authentication service "
            "including JWT token management, password hashing, and session handling.\n\n"
            "### Architecture\n\n"
            "The auth service is a stateless REST API built with FastAPI. It issues "
            "short-lived access tokens and long-lived refresh tokens stored in httpOnly "
            "cookies. Passwords are hashed using bcrypt with a cost factor of 12.\n\n"
            "### Endpoints\n\n"
            "- `POST /auth/register` — register a new user\n"
            "- `POST /auth/login` — authenticate and receive tokens\n"
            "- `POST /auth/refresh` — exchange refresh token for new access token\n"
            "- `POST /auth/logout` — invalidate refresh token\n"
        )

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.tech_spec.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.tech_spec.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.tech_spec.TechSpecRepository") as MockTSR,
        patch("bmad_engine.orchestrator.handlers.tech_spec.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.orchestrator.handlers.tech_spec.EpicRepository") as MockER,
        patch("bmad_engine.orchestrator.handlers.tech_spec.StoryRepository") as MockStR,
        patch("bmad_engine.orchestrator.handlers.tech_spec.SprintRepository") as MockSpR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_spec = MagicMock(); mock_spec.id = "ts-001"
        mock_tsr = MagicMock(); mock_tsr.create = AsyncMock(return_value=mock_spec)
        MockTSR.return_value = mock_tsr

        mock_pdr = MagicMock(); mock_pdr.get = AsyncMock(return_value=None)
        MockPDR.return_value = mock_pdr

        mock_er = MagicMock(); mock_er.list_for_project = AsyncMock(return_value=[])
        MockER.return_value = mock_er

        mock_str = MagicMock(); mock_str.list_for_project = AsyncMock(return_value=[])
        MockStR.return_value = mock_str

        mock_spr = MagicMock(); mock_spr.list_for_project = AsyncMock(return_value=[])
        MockSpR.return_value = mock_spr

        handler = TechSpecHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, "Build auth service", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    event_kinds = [type(e).__name__ for e in events]
    assert "ArtifactCreated" in event_kinds
    assert "SkillComplete" in event_kinds

    complete = next(e for e in events if isinstance(e, SkillComplete))
    assert complete.artifacts[0]["type"] == "tech-spec"

    _, kwargs = mock_tsr.create.call_args
    assert kwargs["title"] == "Auth Service"
    assert kwargs["slug"] == "auth-service"


# ---------------------------------------------------------------------------
# SingleStoryHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_single_story_handler_creates_row(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.epics_stories import SingleStoryHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-create-story")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-create-story")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        yield (
            "## Story: User Registration\n"
            "As a user I want to register.\n\n"
            "**Acceptance Criteria:**\n- [ ] Can register with email\n"
        )

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()
    events = []

    with (
        patch("bmad_engine.orchestrator.handlers.epics_stories.SkillSessionRepository") as MockSSR,
        patch("bmad_engine.orchestrator.handlers.epics_stories.ConversationTurnRepository") as MockCTR,
        patch("bmad_engine.orchestrator.handlers.epics_stories.StoryRepository") as MockSR,
    ):
        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_story = MagicMock(); mock_story.id = "story-001"
        mock_story_r = MagicMock()
        mock_story_r.create = AsyncMock(return_value=mock_story)
        mock_story_r.next_sequence = AsyncMock(return_value=1)
        MockSR.return_value = mock_story_r

        handler = SingleStoryHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, "Register new user", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    assert any(isinstance(e, ArtifactCreated) for e in events)
    assert any(isinstance(e, SkillComplete) for e in events)

    _, kwargs = mock_story_r.create.call_args
    assert kwargs["title"] == "User Registration"
    assert len(kwargs["acceptance_criteria"]) == 1
