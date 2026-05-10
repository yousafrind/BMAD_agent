"""Repositories — one per top-level entity type."""
from __future__ import annotations

from datetime import datetime
from typing import Sequence

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bmad_engine.db.models import (
    BrainstormSession,
    ConversationTurn,
    ElicitationRun,
    Epic,
    PlanningDocument,
    Project,
    ProjectContext,
    ReviewFinding,
    SkillSession,
    Sprint,
    SprintStory,
    Story,
    TaskRun,
    TechSpec,
    TestArchitectureDocument,
)


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, project: Project) -> Project:
        self._session.add(project)
        await self._session.flush()
        await self._session.refresh(project)
        return project

    async def get(self, project_id: str) -> Project | None:
        result = await self._session.execute(
            sa.select(Project).where(Project.id == project_id)
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Project | None:
        result = await self._session.execute(
            sa.select(Project).where(Project.name == name)
        )
        return result.scalar_one_or_none()

    async def list_all(self) -> Sequence[Project]:
        result = await self._session.execute(
            sa.select(Project).order_by(Project.created_at.desc())
        )
        return result.scalars().all()


class SkillSessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        skill_name: str,
        skill_kind: str,
        parent_session_id: str | None = None,
    ) -> SkillSession:
        row = SkillSession(
            project_id=project_id,
            skill_name=skill_name,
            skill_kind=skill_kind,
            parent_session_id=parent_session_id,
            status="active",
            resolved_customization={},
        )
        self._session.add(row)
        await self._session.flush()
        await self._session.refresh(row)
        return row

    async def get(self, session_id: str) -> SkillSession | None:
        result = await self._session.execute(
            sa.select(SkillSession).where(SkillSession.id == session_id)
        )
        return result.scalar_one_or_none()

    async def list_for_project(
        self, project_id: str, *, status: str | None = None
    ) -> Sequence[SkillSession]:
        q = sa.select(SkillSession).where(
            SkillSession.project_id == project_id
        )
        if status:
            q = q.where(SkillSession.status == status)
        q = q.order_by(SkillSession.created_at.desc())
        result = await self._session.execute(q)
        return result.scalars().all()

    async def save(self, row: SkillSession) -> None:
        await self._session.flush()

    async def mark_complete(self, row: SkillSession) -> None:
        row.status = "complete"
        row.completed_at = datetime.utcnow()
        await self._session.flush()

    async def mark_error(self, row: SkillSession, message: str) -> None:
        row.status = "error"
        row.error_at = datetime.utcnow()
        row.error_message = message
        await self._session.flush()


class ConversationTurnRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        project_id: str,
        session_id: str,
        role: str,
        content: str,
        step_or_stage_id: str | None = None,
    ) -> ConversationTurn:
        turn = ConversationTurn(
            project_id=project_id,
            session_id=session_id,
            role=role,
            content=content,
            step_or_stage_id=step_or_stage_id,
        )
        self._session.add(turn)
        await self._session.flush()
        return turn

    async def list_for_session(self, session_id: str) -> Sequence[ConversationTurn]:
        result = await self._session.execute(
            sa.select(ConversationTurn)
            .where(ConversationTurn.session_id == session_id)
            .order_by(ConversationTurn.created_at)
        )
        return result.scalars().all()


class PlanningDocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, project_id: str, doc_type: str) -> PlanningDocument | None:
        result = await self._session.execute(
            sa.select(PlanningDocument)
            .where(
                PlanningDocument.project_id == project_id,
                PlanningDocument.doc_type == doc_type,
            )
            .order_by(PlanningDocument.version.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        project_id: str,
        doc_type: str,
        output_path: str,
        status: str = "generating",
    ) -> PlanningDocument:
        doc = PlanningDocument(
            project_id=project_id,
            doc_type=doc_type,
            content="",
            version=1,
            status=status,
            upstream_snapshot={},
            output_path=output_path,
        )
        self._session.add(doc)
        await self._session.flush()
        await self._session.refresh(doc)
        return doc

    async def update_content(self, doc: PlanningDocument, content: str) -> None:
        doc.content = content
        await self._session.flush()

    async def mark_complete(self, doc: PlanningDocument) -> None:
        doc.status = "complete"
        await self._session.flush()

    async def approve(self, doc: PlanningDocument) -> None:
        doc.status = "approved"
        doc.approved_at = datetime.utcnow()
        await self._session.flush()

    async def list_for_project(self, project_id: str) -> Sequence[PlanningDocument]:
        result = await self._session.execute(
            sa.select(PlanningDocument)
            .where(PlanningDocument.project_id == project_id)
            .order_by(PlanningDocument.doc_type, PlanningDocument.version.desc())
        )
        return result.scalars().all()

    async def create_new_version(
        self, existing: PlanningDocument, new_content: str
    ) -> PlanningDocument:
        """Create version+1 of an existing doc, preserving history."""
        doc = PlanningDocument(
            project_id=existing.project_id,
            doc_type=existing.doc_type,
            content=new_content,
            version=existing.version + 1,
            status="complete",
            upstream_snapshot=existing.upstream_snapshot,
            output_path=existing.output_path,
        )
        self._session.add(doc)
        await self._session.flush()
        await self._session.refresh(doc)
        return doc


class ReviewFindingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        project_id: str,
        source_skill: str,
        source_session_id: str,
        severity: str,
        title: str,
        description: str = "",
        file_ref: str | None = None,
        target_artifact_type: str | None = None,
        target_artifact_id: str | None = None,
    ) -> ReviewFinding:
        finding = ReviewFinding(
            project_id=project_id,
            source_skill=source_skill,
            source_session_id=source_session_id,
            severity=severity,
            title=title,
            description=description,
            file_ref=file_ref,
            target_artifact_type=target_artifact_type,
            target_artifact_id=target_artifact_id,
            status="open",
        )
        self._session.add(finding)
        await self._session.flush()
        await self._session.refresh(finding)
        return finding

    async def get(self, finding_id: str) -> ReviewFinding | None:
        result = await self._session.execute(
            sa.select(ReviewFinding).where(ReviewFinding.id == finding_id)
        )
        return result.scalar_one_or_none()

    async def list_for_project(
        self, project_id: str, *, status: str | None = None
    ) -> Sequence[ReviewFinding]:
        q = sa.select(ReviewFinding).where(ReviewFinding.project_id == project_id)
        if status:
            q = q.where(ReviewFinding.status == status)
        q = q.order_by(ReviewFinding.found_at.desc())
        result = await self._session.execute(q)
        return result.scalars().all()

    async def update_status(
        self,
        finding: ReviewFinding,
        status: str,
        notes: str | None = None,
    ) -> None:
        finding.status = status
        if notes:
            finding.resolution_notes = notes
        if status in ("fixed", "dismissed", "wont_fix", "accepted"):
            finding.resolved_at = datetime.utcnow()
        await self._session.flush()


class ProjectContextRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, project_id: str) -> ProjectContext | None:
        result = await self._session.execute(
            sa.select(ProjectContext).where(ProjectContext.project_id == project_id)
        )
        return result.scalar_one_or_none()

    async def create_or_update(
        self,
        project_id: str,
        content: str,
        *,
        is_user_authored: bool = False,
    ) -> ProjectContext:
        existing = await self.get(project_id)
        if existing:
            existing.content = content
            existing.is_user_authored = is_user_authored
            existing.last_generated_at = datetime.utcnow()
            existing.last_edited_at = datetime.utcnow()
            await self._session.flush()
            return existing

        ctx_row = ProjectContext(
            project_id=project_id,
            content=content,
            is_user_authored=is_user_authored,
            last_generated_at=datetime.utcnow(),
            last_edited_at=datetime.utcnow(),
        )
        self._session.add(ctx_row)
        await self._session.flush()
        await self._session.refresh(ctx_row)
        return ctx_row


class EpicRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        slug: str,
        sequence: int,
        name: str,
        description: str = "",
        content: str = "",
        output_path: str = "",
        parent_session_id: str | None = None,
    ) -> Epic:
        epic = Epic(
            project_id=project_id,
            slug=slug,
            sequence=sequence,
            name=name,
            description=description,
            content=content,
            status="draft",
            upstream_snapshot={},
            output_path=output_path,
            parent_session_id=parent_session_id,
        )
        self._session.add(epic)
        await self._session.flush()
        await self._session.refresh(epic)
        return epic

    async def get(self, epic_id: str) -> Epic | None:
        result = await self._session.execute(
            sa.select(Epic).where(Epic.id == epic_id)
        )
        return result.scalar_one_or_none()

    async def list_for_project(self, project_id: str) -> Sequence[Epic]:
        result = await self._session.execute(
            sa.select(Epic)
            .where(Epic.project_id == project_id)
            .order_by(Epic.sequence)
        )
        return result.scalars().all()

    async def next_sequence(self, project_id: str) -> int:
        result = await self._session.execute(
            sa.select(sa.func.max(Epic.sequence)).where(Epic.project_id == project_id)
        )
        max_seq = result.scalar_one_or_none()
        return (max_seq or 0) + 1


class StoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        epic_id: str | None = None,
        slug: str,
        sequence: int,
        title: str,
        content: str = "",
        acceptance_criteria: list[dict] | None = None,
        output_path: str = "",
        parent_session_id: str | None = None,
    ) -> Story:
        story = Story(
            project_id=project_id,
            epic_id=epic_id,
            slug=slug,
            sequence=sequence,
            title=title,
            content=content,
            status="draft",
            acceptance_criteria=acceptance_criteria or [],
            implementation_tasks=[],
            upstream_snapshot={},
            output_path=output_path,
            parent_session_id=parent_session_id,
        )
        self._session.add(story)
        await self._session.flush()
        await self._session.refresh(story)
        return story

    async def list_for_project(self, project_id: str) -> Sequence[Story]:
        result = await self._session.execute(
            sa.select(Story)
            .where(Story.project_id == project_id)
            .order_by(Story.sequence)
        )
        return result.scalars().all()

    async def next_sequence(self, project_id: str) -> int:
        result = await self._session.execute(
            sa.select(sa.func.max(Story.sequence)).where(Story.project_id == project_id)
        )
        max_seq = result.scalar_one_or_none()
        return (max_seq or 0) + 1


class TechSpecRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        slug: str,
        title: str,
        content: str = "",
        output_path: str = "",
        parent_session_id: str | None = None,
    ) -> TechSpec:
        spec = TechSpec(
            project_id=project_id,
            slug=slug,
            title=title,
            content=content,
            status="draft",
            output_path=output_path,
            parent_session_id=parent_session_id,
        )
        self._session.add(spec)
        await self._session.flush()
        await self._session.refresh(spec)
        return spec

    async def list_for_project(self, project_id: str) -> Sequence[TechSpec]:
        result = await self._session.execute(
            sa.select(TechSpec).where(TechSpec.project_id == project_id)
        )
        return result.scalars().all()


class SprintRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        sequence: int,
        name: str,
        sprint_status_yaml: str = "",
        output_path: str = "",
        parent_session_id: str | None = None,
    ) -> Sprint:
        sprint = Sprint(
            project_id=project_id,
            sequence=sequence,
            name=name,
            status="planning",
            sprint_status_yaml=sprint_status_yaml,
            output_path=output_path,
        )
        self._session.add(sprint)
        await self._session.flush()
        await self._session.refresh(sprint)
        return sprint

    async def next_sequence(self, project_id: str) -> int:
        result = await self._session.execute(
            sa.select(sa.func.max(Sprint.sequence)).where(
                Sprint.project_id == project_id
            )
        )
        max_seq = result.scalar_one_or_none()
        return (max_seq or 0) + 1

    async def list_for_project(self, project_id: str) -> Sequence[Sprint]:
        result = await self._session.execute(
            sa.select(Sprint)
            .where(Sprint.project_id == project_id)
            .order_by(Sprint.sequence)
        )
        return result.scalars().all()


class SprintStoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        sprint_id: str,
        story_id: str,
        sequence: int,
        notes: str | None = None,
    ) -> SprintStory:
        ss = SprintStory(
            sprint_id=sprint_id,
            story_id=story_id,
            sequence=sequence,
            status="planned",
            notes=notes,
        )
        self._session.add(ss)
        await self._session.flush()
        await self._session.refresh(ss)
        return ss

    async def list_for_sprint(self, sprint_id: str) -> Sequence[SprintStory]:
        result = await self._session.execute(
            sa.select(SprintStory)
            .where(SprintStory.sprint_id == sprint_id)
            .order_by(SprintStory.sequence)
        )
        return result.scalars().all()


class ElicitationRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        target_artifact_type: str,
        target_artifact_id: str,
        method: str,
        output: str = "",
        target_version: int | None = None,
        parent_session_id: str | None = None,
    ) -> ElicitationRun:
        run = ElicitationRun(
            project_id=project_id,
            target_artifact_type=target_artifact_type,
            target_artifact_id=target_artifact_id,
            target_version=target_version,
            method=method,
            output=output,
            accepted=False,
            parent_session_id=parent_session_id,
        )
        self._session.add(run)
        await self._session.flush()
        await self._session.refresh(run)
        return run

    async def mark_complete(self, run: ElicitationRun, accepted: bool = False) -> None:
        run.completed_at = datetime.utcnow()
        run.accepted = accepted
        await self._session.flush()


class BrainstormSessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        topic: str,
        goals: str | None = None,
        constraints: str | None = None,
        raw_output: str = "",
        techniques_used: list[str] | None = None,
        prioritized_ideas: list[dict] | None = None,
        parent_session_id: str | None = None,
    ) -> BrainstormSession:
        bs = BrainstormSession(
            project_id=project_id,
            topic=topic,
            goals=goals,
            constraints=constraints,
            raw_output=raw_output,
            techniques_used=techniques_used or [],
            prioritized_ideas=prioritized_ideas or [],
            parent_session_id=parent_session_id,
        )
        self._session.add(bs)
        await self._session.flush()
        await self._session.refresh(bs)
        return bs

    async def mark_complete(self, bs: BrainstormSession) -> None:
        bs.completed_at = datetime.utcnow()
        await self._session.flush()


class TestArchDocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        doc_type: str,
        content: str = "",
        output_path: str = "",
        parent_session_id: str | None = None,
    ) -> TestArchitectureDocument:
        doc = TestArchitectureDocument(
            project_id=project_id,
            doc_type=doc_type,
            content=content,
            version=1,
            status="complete",
            upstream_snapshot={},
            output_path=output_path,
            parent_session_id=parent_session_id,
        )
        self._session.add(doc)
        await self._session.flush()
        await self._session.refresh(doc)
        return doc

    async def list_for_project(self, project_id: str) -> Sequence[TestArchitectureDocument]:
        result = await self._session.execute(
            sa.select(TestArchitectureDocument)
            .where(TestArchitectureDocument.project_id == project_id)
            .order_by(TestArchitectureDocument.doc_type)
        )
        return result.scalars().all()


class TaskRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        project_id: str,
        skill_name: str,
        input: dict,
        output: str | None = None,
        parent_session_id: str | None = None,
    ) -> TaskRun:
        run = TaskRun(
            project_id=project_id,
            skill_name=skill_name,
            input=input,
            output=output,
            status="complete",
            parent_session_id=parent_session_id,
        )
        self._session.add(run)
        await self._session.flush()
        await self._session.refresh(run)
        return run
