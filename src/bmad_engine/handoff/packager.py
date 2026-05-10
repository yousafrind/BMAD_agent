"""Handoff packager — collects all project artifacts into a HandoffPackage row."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bmad_engine.db.models import HandoffPackage
from bmad_engine.db.repositories import (
    EpicRepository,
    PlanningDocumentRepository,
    ReviewFindingRepository,
    SprintRepository,
    StoryRepository,
    TechSpecRepository,
    TestArchDocumentRepository,
)


class HandoffPackageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def next_version(self, project_id: str) -> int:
        result = await self._session.execute(
            sa.select(sa.func.max(HandoffPackage.version)).where(
                HandoffPackage.project_id == project_id
            )
        )
        max_v = result.scalar_one_or_none()
        return (max_v or 0) + 1

    async def create(
        self,
        *,
        project_id: str,
        version: int,
        snapshot: dict,
        artifact_count: dict,
        download_path: str | None = None,
        readiness_decision: str = "PASS",
        readiness_notes: str | None = None,
    ) -> HandoffPackage:
        pkg = HandoffPackage(
            project_id=project_id,
            version=version,
            status="ready",
            readiness_decision=readiness_decision,
            readiness_notes=readiness_notes,
            snapshot=snapshot,
            artifact_count=artifact_count,
            download_path=download_path,
            finalized_at=datetime.utcnow(),
        )
        self._session.add(pkg)
        await self._session.flush()
        await self._session.refresh(pkg)
        return pkg

    async def get(self, package_id: str) -> HandoffPackage | None:
        result = await self._session.execute(
            sa.select(HandoffPackage).where(HandoffPackage.id == package_id)
        )
        return result.scalar_one_or_none()

    async def list_for_project(self, project_id: str) -> list[HandoffPackage]:
        result = await self._session.execute(
            sa.select(HandoffPackage)
            .where(HandoffPackage.project_id == project_id)
            .order_by(HandoffPackage.version.desc())
        )
        return list(result.scalars().all())


async def flush_artifacts_to_disk(
    project_id: str,
    output_root: str,
    db_session: AsyncSession,
) -> dict[str, int]:
    """Write all implementation artifacts from DB to disk before zipping.

    Creates the canonical directory tree under ``output_root`` and writes:
      - implementation-artifacts/epics/epic-{slug}.md   — one per Epic row
      - implementation-artifacts/stories/story-{slug}.md — one per Story row
      - implementation-artifacts/sprint-status.yaml      — combined sprint YAML

    Also updates each row's ``output_path`` so ``build_snapshot`` picks up the
    correct paths when it reads them from DB immediately after this call.

    Returns a summary ``{type: count}`` of files written.
    """
    root = Path(output_root)
    epics_dir = root / "implementation-artifacts" / "epics"
    stories_dir = root / "implementation-artifacts" / "stories"
    impl_dir = root / "implementation-artifacts"
    epics_dir.mkdir(parents=True, exist_ok=True)
    stories_dir.mkdir(parents=True, exist_ok=True)

    epic_repo = EpicRepository(db_session)
    story_repo = StoryRepository(db_session)
    sprint_repo = SprintRepository(db_session)

    written: dict[str, int] = {"epics": 0, "stories": 0, "sprints": 0}

    # --- Epics ---
    epics = await epic_repo.list_for_project(project_id)
    for epic in epics:
        path = epics_dir / f"epic-{epic.slug}.md"
        content = epic.content or f"# {epic.name}\n\n{epic.description or ''}\n"
        path.write_text(content, encoding="utf-8")
        epic.output_path = str(path)
        db_session.add(epic)
        written["epics"] += 1

    # --- Stories ---
    stories = await story_repo.list_for_project(project_id)
    for story in stories:
        path = stories_dir / f"story-{story.slug}.md"
        content = story.content or f"# {story.title}\n\n*No content generated.*\n"
        path.write_text(content, encoding="utf-8")
        story.output_path = str(path)
        db_session.add(story)
        written["stories"] += 1

    # --- Sprints → single combined sprint-status.yaml ---
    sprints = await sprint_repo.list_for_project(project_id)
    if sprints:
        sprint_status_path = impl_dir / "sprint-status.yaml"
        yaml_parts: list[str] = []
        for sp in sorted(sprints, key=lambda s: s.sequence):
            header = f"# Sprint {sp.sequence}: {sp.name}"
            body = sp.sprint_status_yaml.strip() if sp.sprint_status_yaml else f"status: {sp.status}"
            yaml_parts.append(f"{header}\n{body}")
        sprint_status_path.write_text("\n\n---\n\n".join(yaml_parts), encoding="utf-8")
        for sp in sprints:
            sp.output_path = str(sprint_status_path)
            db_session.add(sp)
        written["sprints"] = len(sprints)

    await db_session.flush()
    return written


async def build_snapshot(project_id: str, db_session: AsyncSession) -> tuple[dict, dict]:
    """Collect all project artifacts into a snapshot dict + count dict.

    Returns:
        (snapshot, artifact_count) where:
          snapshot  — full JSON-serialisable representation of all artifacts
          artifact_count — {type: count} dict
    """
    doc_repo = PlanningDocumentRepository(db_session)
    epic_repo = EpicRepository(db_session)
    story_repo = StoryRepository(db_session)
    tech_repo = TechSpecRepository(db_session)
    test_repo = TestArchDocumentRepository(db_session)
    sprint_repo = SprintRepository(db_session)
    finding_repo = ReviewFindingRepository(db_session)

    # Collect latest version of each planning doc type
    all_plan_docs = await doc_repo.list_for_project(project_id)
    seen_types: set[str] = set()
    plan_docs: list[dict] = []
    for doc in all_plan_docs:
        if doc.doc_type in seen_types:
            continue
        seen_types.add(doc.doc_type)
        plan_docs.append({
            "id": doc.id,
            "doc_type": doc.doc_type,
            "version": doc.version,
            "status": doc.status,
            "output_path": doc.output_path,
        })

    epics = await epic_repo.list_for_project(project_id)
    stories = await story_repo.list_for_project(project_id)
    tech_specs = await tech_repo.list_for_project(project_id)
    test_docs = await test_repo.list_for_project(project_id)
    sprints = await sprint_repo.list_for_project(project_id)
    findings = await finding_repo.list_for_project(project_id)

    snapshot = {
        "planning_documents": plan_docs,
        "epics": [{"id": e.id, "slug": e.slug, "name": e.name, "output_path": e.output_path} for e in epics],
        "stories": [{"id": s.id, "slug": s.slug, "title": s.title, "output_path": s.output_path} for s in stories],
        "tech_specs": [{"id": t.id, "slug": t.slug, "title": t.title, "output_path": t.output_path} for t in tech_specs],
        "test_arch_docs": [{"id": d.id, "doc_type": d.doc_type, "output_path": d.output_path} for d in test_docs],
        "sprints": [
            {"id": sp.id, "name": sp.name, "sequence": sp.sequence, "output_path": sp.output_path}
            for sp in sprints
        ],
        "findings": [{"id": f.id, "severity": f.severity, "title": f.title, "status": f.status} for f in findings],
    }

    artifact_count = {
        "planning_documents": len(plan_docs),
        "epics": len(epics),
        "stories": len(stories),
        "tech_specs": len(tech_specs),
        "test_arch_docs": len(test_docs),
        "sprints": len(sprints),
        "findings": len(findings),
    }

    return snapshot, artifact_count
