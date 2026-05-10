"""Cascade engine — propagates planning-doc changes to downstream artifacts."""
from __future__ import annotations

from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from bmad_engine.db.repositories import (
    EpicRepository,
    PlanningDocumentRepository,
    StoryRepository,
    TechSpecRepository,
    TestArchDocumentRepository,
)
from bmad_engine.events import CascadeNotice

# Static dependency graph: upstream doc_type → set of downstream planning doc_types
_DOWNSTREAM_PLAN_DOCS: dict[str, frozenset[str]] = {
    "brief":        frozenset({"prd", "architecture", "ux-spec"}),
    "research":     frozenset({"prd"}),
    "prd":          frozenset({"architecture", "ux-spec"}),
    "architecture": frozenset({"ux-spec"}),
    "ux-spec":      frozenset(),
}

# Which upstream doc_types trigger advisory notices for multi-instance artifacts
_EPIC_STORY_TRIGGERS: frozenset[str] = frozenset({"brief", "prd"})
_TECH_SPEC_TRIGGERS: frozenset[str] = frozenset({"prd", "architecture"})
_TEST_ARCH_TRIGGERS: frozenset[str] = frozenset({"architecture", "prd"})


async def evaluate_cascade(
    project_id: str,
    changed_doc_type: str,
    db_session: AsyncSession,
) -> AsyncIterator[CascadeNotice]:
    """Propagate a planning-document change through all downstream artifacts.

    Yields:
        CascadeNotice for each artifact category affected.

    Side-effects:
        - Downstream PlanningDocuments (not approved) → status = "stale"
        - Multi-instance artifacts (Epics, Stories, TechSpecs, TestArchDocs)
          receive advisory notices only; callers decide whether to refresh.
    """
    doc_repo = PlanningDocumentRepository(db_session)
    epic_repo = EpicRepository(db_session)
    story_repo = StoryRepository(db_session)
    tech_repo = TechSpecRepository(db_session)
    test_repo = TestArchDocumentRepository(db_session)

    # --- 1. Downstream PlanningDocuments ---
    downstream_types = _DOWNSTREAM_PLAN_DOCS.get(changed_doc_type, frozenset())
    stale_plan_count = 0
    for doc_type in downstream_types:
        doc = await doc_repo.get(project_id, doc_type)
        if doc and doc.status not in ("approved", "stale", "generating", "pending"):
            doc.status = "stale"
            await db_session.flush()
            stale_plan_count += 1

    if stale_plan_count:
        yield CascadeNotice(
            source_artifact_type=changed_doc_type,
            affected_count=stale_plan_count,
        )

    # --- 2. Epics & Stories (advisory) ---
    if changed_doc_type in _EPIC_STORY_TRIGGERS:
        epics = await epic_repo.list_for_project(project_id)
        stories = await story_repo.list_for_project(project_id)
        affected = len(epics) + len(stories)
        if affected:
            yield CascadeNotice(
                source_artifact_type=changed_doc_type,
                affected_count=affected,
            )

    # --- 3. TechSpecs (advisory) ---
    if changed_doc_type in _TECH_SPEC_TRIGGERS:
        specs = await tech_repo.list_for_project(project_id)
        if specs:
            yield CascadeNotice(
                source_artifact_type=changed_doc_type,
                affected_count=len(specs),
            )

    # --- 4. TestArchitectureDocuments (advisory) ---
    if changed_doc_type in _TEST_ARCH_TRIGGERS:
        test_docs = await test_repo.list_for_project(project_id)
        if test_docs:
            yield CascadeNotice(
                source_artifact_type=changed_doc_type,
                affected_count=len(test_docs),
            )
