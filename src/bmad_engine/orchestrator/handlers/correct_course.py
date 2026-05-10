"""Correct-course handler — bmad-correct-course."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from bmad_engine.bmad.frontmatter import parse_frontmatter
from bmad_engine.bmad.manifest import ManifestRegistry
from bmad_engine.bmad.skills import SkillLoader
from bmad_engine.bmad.variables import substitute_vars
from bmad_engine.db.models import Project as ProjectRow, SkillSession as SkillSessionRow
from bmad_engine.db.repositories import (
    ConversationTurnRepository,
    PlanningDocumentRepository,
    ReviewFindingRepository,
    SkillSessionRepository,
)
from bmad_engine.events import (
    ArtifactCreated,
    DocStreamToken,
    SkillComplete,
    SkillError,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import parse_findings_from_response
from bmad_engine.orchestrator.prompts import build_stage_prompt


class CorrectCourseHandler:
    """Runs bmad-correct-course, surfacing findings about project drift.

    Assembles all planning docs as context, runs the LLM, then parses the
    response as a set of ReviewFinding rows (same as ValidationHandler).
    """

    def __init__(
        self,
        db_session: AsyncSession,
        files: SkillLoader,
        manifest: ManifestRegistry,
        llm: LlmClient,
        project_row: ProjectRow,
    ) -> None:
        self._db = db_session
        self._files = files
        self._manifest = manifest
        self._llm = llm
        self._project = project_row

    async def run(
        self,
        session_row: SkillSessionRow,
        initial_input: str | None,
        input_queue: asyncio.Queue,
    ) -> AsyncIterator:
        session_repo = SkillSessionRepository(self._db)
        turn_repo = ConversationTurnRepository(self._db)
        doc_repo = PlanningDocumentRepository(self._db)
        finding_repo = ReviewFindingRepository(self._db)

        skills_root = Path(self._project.bmad_skills_root)
        meta_root = Path(self._project.bmad_meta_root)
        activation = activate_skill(
            session_row.skill_name,
            session_row.skill_kind,
            skills_root,
            meta_root,
            self._project,
        )
        ctx = activation.ctx
        session_row.resolved_customization = activation.customization
        await session_repo.save(session_row)

        raw_md = self._files.skill_md(session_row.skill_name)
        _, skill_body = parse_frontmatter(raw_md)
        skill_body = substitute_vars(skill_body, ctx)

        # Gather planning docs as context
        planning_docs = await doc_repo.list_for_project(session_row.project_id)
        seen: set[str] = set()
        context_parts: list[str] = []
        for doc in planning_docs:
            if doc.doc_type in seen or not doc.content:
                continue
            seen.add(doc.doc_type)
            context_parts.append(f"## {doc.doc_type.upper()}\n\n{doc.content[:4000]}")

        user_content = initial_input or "Assess whether the project is on course and identify any drift."
        if context_parts:
            user_content += "\n\n" + "\n\n---\n\n".join(context_parts)

        messages = build_stage_prompt(
            skill_body,
            skill_body,
            ctx,
            conversation_history=[{"role": "user", "content": user_content}],
        )

        response_chunks: list[str] = []
        try:
            async for token in self._llm.stream(
                messages,
                agent_id=session_row.skill_name,
                skill_kind="stage_workflow",
            ):
                response_chunks.append(token)
                yield DocStreamToken(token=token, doc_type="correct-course")
        except Exception as exc:
            await session_repo.mark_error(session_row, str(exc))
            yield SkillError(message=str(exc))
            return

        response = "".join(response_chunks)
        await turn_repo.add(
            project_id=session_row.project_id,
            session_id=session_row.id,
            role="assistant",
            content=response,
        )

        findings = parse_findings_from_response(response)
        finding_ids: list[str] = []
        for f in findings:
            row = await finding_repo.add(
                project_id=session_row.project_id,
                source_skill=session_row.skill_name,
                source_session_id=session_row.id,
                severity=f["severity"],
                title=f["title"],
                description=f.get("description", ""),
            )
            finding_ids.append(row.id)
            yield ArtifactCreated(artifact_type="finding", artifact_id=row.id)

        await session_repo.mark_complete(session_row)
        yield SkillComplete(
            artifacts=[{"type": "finding", "id": fid} for fid in finding_ids]
        )
