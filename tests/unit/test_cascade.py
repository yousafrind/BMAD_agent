"""Tests for the cascade engine."""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from bmad_engine.cascade.engine import (
    _DOWNSTREAM_PLAN_DOCS,
    _EPIC_STORY_TRIGGERS,
    _TECH_SPEC_TRIGGERS,
    _TEST_ARCH_TRIGGERS,
    evaluate_cascade,
)


# ---------------------------------------------------------------------------
# Static graph checks
# ---------------------------------------------------------------------------


def test_brief_downstream_includes_prd():
    assert "prd" in _DOWNSTREAM_PLAN_DOCS["brief"]


def test_prd_downstream_includes_architecture():
    assert "architecture" in _DOWNSTREAM_PLAN_DOCS["prd"]


def test_architecture_downstream_includes_ux_spec():
    assert "ux-spec" in _DOWNSTREAM_PLAN_DOCS["architecture"]


def test_ux_spec_has_no_downstream():
    assert len(_DOWNSTREAM_PLAN_DOCS["ux-spec"]) == 0


def test_epic_story_triggers_include_prd():
    assert "prd" in _EPIC_STORY_TRIGGERS
    assert "brief" in _EPIC_STORY_TRIGGERS


def test_tech_spec_triggers():
    assert "architecture" in _TECH_SPEC_TRIGGERS
    assert "prd" in _TECH_SPEC_TRIGGERS


def test_test_arch_triggers():
    assert "architecture" in _TEST_ARCH_TRIGGERS


# ---------------------------------------------------------------------------
# evaluate_cascade — marks downstream plan docs stale
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cascade_marks_prd_stale_when_brief_changes():
    """Changing 'brief' should mark the 'prd' planning doc stale."""
    mock_prd = MagicMock()
    mock_prd.status = "complete"

    async def fake_doc_get(project_id, doc_type):
        if doc_type == "prd":
            return mock_prd
        return None

    db = MagicMock()
    db.flush = AsyncMock()

    with (
        patch("bmad_engine.cascade.engine.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.cascade.engine.EpicRepository") as MockER,
        patch("bmad_engine.cascade.engine.StoryRepository") as MockSR,
        patch("bmad_engine.cascade.engine.TechSpecRepository") as MockTR,
        patch("bmad_engine.cascade.engine.TestArchDocumentRepository") as MockTAR,
    ):
        mock_doc_repo = MagicMock()
        mock_doc_repo.get = AsyncMock(side_effect=fake_doc_get)
        MockPDR.return_value = mock_doc_repo

        mock_epic_repo = MagicMock()
        mock_epic_repo.list_for_project = AsyncMock(return_value=[])
        MockER.return_value = mock_epic_repo

        mock_story_repo = MagicMock()
        mock_story_repo.list_for_project = AsyncMock(return_value=[])
        MockSR.return_value = mock_story_repo

        mock_tech_repo = MagicMock()
        mock_tech_repo.list_for_project = AsyncMock(return_value=[])
        MockTR.return_value = mock_tech_repo

        mock_test_repo = MagicMock()
        mock_test_repo.list_for_project = AsyncMock(return_value=[])
        MockTAR.return_value = mock_test_repo

        notices = []
        async for notice in evaluate_cascade("proj-1", "brief", db):
            notices.append(notice)

    assert mock_prd.status == "stale"
    assert len(notices) >= 1


@pytest.mark.asyncio
async def test_cascade_skips_approved_docs():
    """Approved documents must never be auto-cascaded to stale."""
    mock_prd = MagicMock()
    mock_prd.status = "approved"

    async def fake_doc_get(project_id, doc_type):
        if doc_type == "prd":
            return mock_prd
        return None

    db = MagicMock()
    db.flush = AsyncMock()

    with (
        patch("bmad_engine.cascade.engine.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.cascade.engine.EpicRepository") as MockER,
        patch("bmad_engine.cascade.engine.StoryRepository") as MockSR,
        patch("bmad_engine.cascade.engine.TechSpecRepository") as MockTR,
        patch("bmad_engine.cascade.engine.TestArchDocumentRepository") as MockTAR,
    ):
        mock_doc_repo = MagicMock()
        mock_doc_repo.get = AsyncMock(side_effect=fake_doc_get)
        MockPDR.return_value = mock_doc_repo

        for MockRepo in (MockER, MockSR, MockTR, MockTAR):
            m = MagicMock()
            m.list_for_project = AsyncMock(return_value=[])
            MockRepo.return_value = m

        async for _ in evaluate_cascade("proj-1", "brief", db):
            pass

    # Approved doc must NOT become stale
    assert mock_prd.status == "approved"


@pytest.mark.asyncio
async def test_cascade_emits_notice_for_epics_when_prd_changes():
    """Changing 'prd' should emit a CascadeNotice for epic/story artifacts."""
    mock_epic = MagicMock()
    mock_story = MagicMock()

    db = MagicMock()
    db.flush = AsyncMock()

    with (
        patch("bmad_engine.cascade.engine.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.cascade.engine.EpicRepository") as MockER,
        patch("bmad_engine.cascade.engine.StoryRepository") as MockSR,
        patch("bmad_engine.cascade.engine.TechSpecRepository") as MockTR,
        patch("bmad_engine.cascade.engine.TestArchDocumentRepository") as MockTAR,
    ):
        mock_doc_repo = MagicMock()
        mock_doc_repo.get = AsyncMock(return_value=None)
        MockPDR.return_value = mock_doc_repo

        mock_epic_repo = MagicMock()
        mock_epic_repo.list_for_project = AsyncMock(return_value=[mock_epic])
        MockER.return_value = mock_epic_repo

        mock_story_repo = MagicMock()
        mock_story_repo.list_for_project = AsyncMock(return_value=[mock_story])
        MockSR.return_value = mock_story_repo

        mock_tech_repo = MagicMock()
        mock_tech_repo.list_for_project = AsyncMock(return_value=[])
        MockTR.return_value = mock_tech_repo

        mock_test_repo = MagicMock()
        mock_test_repo.list_for_project = AsyncMock(return_value=[])
        MockTAR.return_value = mock_test_repo

        notices = []
        async for notice in evaluate_cascade("proj-1", "prd", db):
            notices.append(notice)

    from bmad_engine.events import CascadeNotice

    assert any(isinstance(n, CascadeNotice) and n.affected_count == 2 for n in notices)


@pytest.mark.asyncio
async def test_cascade_no_notices_when_no_downstream():
    """Changing 'ux-spec' (leaf node) should emit no planning-doc notices."""
    db = MagicMock()
    db.flush = AsyncMock()

    with (
        patch("bmad_engine.cascade.engine.PlanningDocumentRepository") as MockPDR,
        patch("bmad_engine.cascade.engine.EpicRepository") as MockER,
        patch("bmad_engine.cascade.engine.StoryRepository") as MockSR,
        patch("bmad_engine.cascade.engine.TechSpecRepository") as MockTR,
        patch("bmad_engine.cascade.engine.TestArchDocumentRepository") as MockTAR,
    ):
        mock_doc_repo = MagicMock()
        mock_doc_repo.get = AsyncMock(return_value=None)
        MockPDR.return_value = mock_doc_repo

        for MockRepo in (MockER, MockSR, MockTR, MockTAR):
            m = MagicMock()
            m.list_for_project = AsyncMock(return_value=[])
            MockRepo.return_value = m

        notices = []
        async for notice in evaluate_cascade("proj-1", "ux-spec", db):
            notices.append(notice)

    assert notices == []
