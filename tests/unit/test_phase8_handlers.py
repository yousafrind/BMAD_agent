"""Tests for Phase 8 handlers: validation, edit, project-context."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bmad_engine.orchestrator.parser import parse_findings_from_response


# ---------------------------------------------------------------------------
# parse_findings_from_response
# ---------------------------------------------------------------------------


def test_findings_high_severity():
    response = (
        "## Finding [HIGH]: Missing authentication on admin routes\n"
        "The admin endpoints do not require auth tokens.\n\n"
        "## Finding [MEDIUM]: Vague scope statement\n"
        "Section 2.1 lacks specific constraints.\n"
    )
    findings = parse_findings_from_response(response)
    assert len(findings) == 2
    assert findings[0]["severity"] == "high"
    assert "Missing authentication" in findings[0]["title"]
    assert findings[1]["severity"] == "medium"


def test_findings_bracketed_pattern():
    response = "[HIGH] The PRD lacks acceptance criteria\n[LOW] Minor typo in section 3\n"
    findings = parse_findings_from_response(response)
    assert any(f["severity"] == "high" for f in findings)
    assert any(f["severity"] == "low" for f in findings)


def test_findings_bold_pattern():
    response = "**[MEDIUM] Ambiguous timeline**\nThe dates are not clearly specified.\n"
    findings = parse_findings_from_response(response)
    assert len(findings) >= 1
    assert findings[0]["severity"] == "medium"


def test_findings_fallback_when_no_structured_findings():
    response = "Everything looks good. No issues found."
    findings = parse_findings_from_response(response)
    assert len(findings) == 1
    assert findings[0]["severity"] == "info"
    assert findings[0]["title"] == "Validation review"


def test_findings_info_severity():
    response = "## Finding [INFO]: Consider adding examples\nExamples would improve clarity.\n"
    findings = parse_findings_from_response(response)
    assert findings[0]["severity"] == "info"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_skill_tree(tmp_path: Path, skill_name: str, content: str = "# Skill\nInstructions.") -> tuple:
    skills = tmp_path / "skills"
    skill_dir = skills / skill_name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {skill_name}\ndescription: {skill_name}\n---\n\n{content}"
    )
    (skill_dir / "customize.toml").write_text('[workflow]\nmode = "interactive"\n')

    meta = tmp_path / "meta"
    (meta / "bmm").mkdir(parents=True)
    (meta / "bmm" / "config.yaml").write_text(
        f"user_name: TestUser\nproject_name: test\n"
        f"planning_artifacts: {str(tmp_path / 'out' / 'planning')}\n"
    )
    return skills, meta


def _mock_project_row(skills, meta):
    row = MagicMock()
    row.id = "proj-ph8"
    row.name = "test-project"
    row.user_name = "TestUser"
    row.user_skill_level = "intermediate"
    row.communication_language = "English"
    row.document_output_language = "English"
    row.bmad_skills_root = str(skills)
    row.bmad_meta_root = str(meta)
    return row


def _mock_session_row(skill_name: str, skill_kind: str = "stage_workflow"):
    from bmad_engine.db.models import SkillSession as SkillSessionRow
    s = MagicMock(spec=SkillSessionRow)
    s.id = "sess-ph8"
    s.project_id = "proj-ph8"
    s.skill_name = skill_name
    s.skill_kind = skill_kind
    s.current_step_id = None
    s.current_stage_id = None
    s.status = "active"
    s.resolved_customization = {}
    s.target_artifact_type = None
    s.target_artifact_id = None
    return s


def _patch_repos():
    """Return context manager that patches all three repos used by Phase 8 handlers."""
    import contextlib
    from unittest.mock import AsyncMock, MagicMock, patch

    @contextlib.contextmanager
    def _ctx(extra_patches=None):
        patches = [
            patch("bmad_engine.orchestrator.handlers.validation.SkillSessionRepository"),
            patch("bmad_engine.orchestrator.handlers.validation.ConversationTurnRepository"),
            patch("bmad_engine.orchestrator.handlers.validation.PlanningDocumentRepository"),
            patch("bmad_engine.orchestrator.handlers.validation.ReviewFindingRepository"),
            patch("bmad_engine.orchestrator.handlers.edit.SkillSessionRepository"),
            patch("bmad_engine.orchestrator.handlers.edit.ConversationTurnRepository"),
            patch("bmad_engine.orchestrator.handlers.edit.PlanningDocumentRepository"),
            patch("bmad_engine.orchestrator.handlers.project_context.SkillSessionRepository"),
            patch("bmad_engine.orchestrator.handlers.project_context.ConversationTurnRepository"),
            patch("bmad_engine.orchestrator.handlers.project_context.PlanningDocumentRepository"),
            patch("bmad_engine.orchestrator.handlers.project_context.ProjectContextRepository"),
        ]
        with contextlib.ExitStack() as stack:
            mocks = [stack.enter_context(p) for p in patches]
            yield mocks

    return _ctx


# ---------------------------------------------------------------------------
# ValidationHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validation_handler_creates_findings(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.validation import ValidationHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-validate-prd")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-validate-prd")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        for tok in ["## Finding [HIGH]: Missing criteria\nDetails here.\n"]:
            yield tok

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    events = []

    with patch("bmad_engine.orchestrator.handlers.validation.SkillSessionRepository") as MockSSR, \
         patch("bmad_engine.orchestrator.handlers.validation.ConversationTurnRepository") as MockCTR, \
         patch("bmad_engine.orchestrator.handlers.validation.PlanningDocumentRepository") as MockPDR, \
         patch("bmad_engine.orchestrator.handlers.validation.ReviewFindingRepository") as MockFR:

        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_prd = MagicMock()
        mock_prd.content = "Existing PRD content."
        mock_prd.id = "doc-prd-001"
        mock_dr = MagicMock(); mock_dr.get = AsyncMock(return_value=mock_prd)
        MockPDR.return_value = mock_dr

        mock_finding = MagicMock(); mock_finding.id = "finding-001"
        mock_fr = MagicMock(); mock_fr.add = AsyncMock(return_value=mock_finding)
        MockFR.return_value = mock_fr

        handler = ValidationHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, None, asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import SkillComplete

    event_kinds = [type(e).__name__ for e in events]
    assert "DocStreamToken" in event_kinds
    assert "SkillComplete" in event_kinds

    complete = next(e for e in events if isinstance(e, SkillComplete))
    assert complete.artifacts[0]["type"] == "review_findings"
    # finding_repo.add was called at least once
    mock_fr.add.assert_called()


# ---------------------------------------------------------------------------
# EditHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_edit_handler_creates_new_version(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.edit import EditHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-edit-prd")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-edit-prd")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        for tok in ["# Revised PRD\n\nUpdated content here."]:
            yield tok

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    events = []

    with patch("bmad_engine.orchestrator.handlers.edit.SkillSessionRepository") as MockSSR, \
         patch("bmad_engine.orchestrator.handlers.edit.ConversationTurnRepository") as MockCTR, \
         patch("bmad_engine.orchestrator.handlers.edit.PlanningDocumentRepository") as MockPDR:

        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_existing = MagicMock()
        mock_existing.content = "Original PRD"
        mock_existing.version = 1
        mock_existing.output_path = str(tmp_path / "out" / "prd.md")
        mock_existing.upstream_snapshot = {}
        mock_existing.project_id = "proj-ph8"
        mock_existing.doc_type = "prd"

        mock_new_doc = MagicMock()
        mock_new_doc.id = "doc-prd-v2"
        mock_new_doc.version = 2

        mock_dr = MagicMock()
        mock_dr.get = AsyncMock(return_value=mock_existing)
        mock_dr.create_new_version = AsyncMock(return_value=mock_new_doc)
        MockPDR.return_value = mock_dr

        handler = EditHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, "Improve the scope section", asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    event_kinds = [type(e).__name__ for e in events]
    assert "ArtifactCreated" in event_kinds
    assert "SkillComplete" in event_kinds

    complete = next(e for e in events if isinstance(e, SkillComplete))
    assert complete.artifacts[0]["type"] == "prd"
    assert complete.artifacts[0]["version"] == 2
    mock_dr.create_new_version.assert_called_once()


@pytest.mark.asyncio
async def test_edit_handler_no_existing_doc_errors(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.edit import EditHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-edit-prd")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-edit-prd")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    mock_llm = MagicMock()
    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    events = []

    with patch("bmad_engine.orchestrator.handlers.edit.SkillSessionRepository") as MockSSR, \
         patch("bmad_engine.orchestrator.handlers.edit.ConversationTurnRepository") as MockCTR, \
         patch("bmad_engine.orchestrator.handlers.edit.PlanningDocumentRepository") as MockPDR:

        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_dr = MagicMock()
        mock_dr.get = AsyncMock(return_value=None)  # no existing doc
        MockPDR.return_value = mock_dr

        handler = EditHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, None, asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import SkillError

    assert any(isinstance(e, SkillError) for e in events)


# ---------------------------------------------------------------------------
# ProjectContextHandler
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_project_context_handler_writes_context(tmp_path):
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.orchestrator.handlers.project_context import ProjectContextHandler

    skills, meta = _make_skill_tree(tmp_path, "bmad-generate-project-context")
    row = _mock_project_row(skills, meta)
    session_row = _mock_session_row("bmad-generate-project-context")

    db = MagicMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    async def token_gen(messages, **kwargs):
        for tok in ["# Project Context\n\nThis project builds a fitness app."]:
            yield tok

    mock_llm = MagicMock()
    mock_llm.stream = token_gen

    files = SkillLoader(skills)
    manifest = ManifestRegistry(skills)
    manifest.load()

    events = []

    with patch("bmad_engine.orchestrator.handlers.project_context.SkillSessionRepository") as MockSSR, \
         patch("bmad_engine.orchestrator.handlers.project_context.ConversationTurnRepository") as MockCTR, \
         patch("bmad_engine.orchestrator.handlers.project_context.PlanningDocumentRepository") as MockPDR, \
         patch("bmad_engine.orchestrator.handlers.project_context.ProjectContextRepository") as MockCR:

        mock_sr = MagicMock(); mock_sr.save = AsyncMock(); mock_sr.mark_complete = AsyncMock(); mock_sr.mark_error = AsyncMock()
        MockSSR.return_value = mock_sr

        mock_tr = MagicMock(); mock_tr.add = AsyncMock()
        MockCTR.return_value = mock_tr

        mock_dr = MagicMock(); mock_dr.list_for_project = AsyncMock(return_value=[])
        MockPDR.return_value = mock_dr

        mock_ctx_row = MagicMock(); mock_ctx_row.id = "ctx-001"
        mock_cr = MagicMock(); mock_cr.create_or_update = AsyncMock(return_value=mock_ctx_row)
        MockCR.return_value = mock_cr

        handler = ProjectContextHandler(
            db_session=db, files=files, manifest=manifest, llm=mock_llm, project_row=row
        )
        async for event in handler.run(session_row, None, asyncio.Queue()):
            events.append(event)

    from bmad_engine.events import ArtifactCreated, SkillComplete

    event_kinds = [type(e).__name__ for e in events]
    assert "ArtifactCreated" in event_kinds
    assert "SkillComplete" in event_kinds

    complete = next(e for e in events if isinstance(e, SkillComplete))
    assert complete.artifacts[0]["type"] == "project-context"

    mock_cr.create_or_update.assert_called_once()
    _, call_kwargs = mock_cr.create_or_update.call_args
    # was called with the project_id and the generated content
    assert "proj-ph8" in mock_cr.create_or_update.call_args.args
