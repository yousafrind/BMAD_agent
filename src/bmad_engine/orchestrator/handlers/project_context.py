"""Project context handler — generates the singleton ProjectContext document."""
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
    ProjectContextRepository,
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
from bmad_engine.orchestrator.prompts import build_stage_prompt


class ProjectContextHandler:
    """Generates (or updates) the project-context singleton.

    Assembles available planning documents as context, runs the
    ``bmad-generate-project-context`` (or equivalent) skill, and persists
    the result to the ``project_contexts`` table.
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
        ctx_repo = ProjectContextRepository(self._db)

        # --- Activation ---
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

        # --- Load SKILL.md ---
        raw_md = self._files.skill_md(session_row.skill_name)
        _, skill_body = parse_frontmatter(raw_md)
        skill_body = substitute_vars(skill_body, ctx)

        # --- Gather existing planning docs as context ---
        planning_docs = await doc_repo.list_for_project(session_row.project_id)
        seen_types: set[str] = set()
        docs_context_parts: list[str] = []
        for doc in planning_docs:
            if doc.doc_type in seen_types:
                continue
            seen_types.add(doc.doc_type)
            if doc.content:
                docs_context_parts.append(
                    f"## {doc.doc_type.upper()}\n\n{doc.content}"
                )

        docs_context = "\n\n---\n\n".join(docs_context_parts)
        user_content = initial_input or "Generate the project context document."
        if docs_context:
            user_content = f"{user_content}\n\n{docs_context}"

        conversation_history: list[dict] = [{"role": "user", "content": user_content}]
        messages = build_stage_prompt(
            skill_body,
            skill_body,
            ctx,
            conversation_history=conversation_history,
        )

        # --- Stream LLM response ---
        response_chunks: list[str] = []
        try:
            async for token in self._llm.stream(
                messages,
                agent_id=session_row.skill_name,
                skill_kind="stage_workflow",
            ):
                response_chunks.append(token)
                yield DocStreamToken(token=token, doc_type="project-context")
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

        # --- Persist project context ---
        ctx_row = await ctx_repo.create_or_update(
            session_row.project_id,
            response,
            is_user_authored=False,
        )

        # Write to disk
        planning_artifacts_dir = Path(ctx.planning_artifacts)
        try:
            planning_artifacts_dir.mkdir(parents=True, exist_ok=True)
            out = planning_artifacts_dir / "project-context.md"
            out.write_text(response, encoding="utf-8")
        except OSError:
            pass

        session_row.target_artifact_type = "project-context"
        session_row.target_artifact_id = ctx_row.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(
            artifact_type="project-context", artifact_id=ctx_row.id
        )
        yield SkillComplete(
            artifacts=[
                {
                    "type": "project-context",
                    "id": ctx_row.id,
                    "path": str(planning_artifacts_dir / "project-context.md"),
                }
            ]
        )
