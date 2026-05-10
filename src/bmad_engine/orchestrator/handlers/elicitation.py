"""Advanced elicitation handler — bmad-advanced-elicitation."""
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
    ElicitationRunRepository,
    PlanningDocumentRepository,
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

_DEFAULT_METHOD = "advanced-elicitation"


class ElicitationHandler:
    """Runs bmad-advanced-elicitation against a target artifact.

    Loads the target artifact as context, streams the LLM response, then
    persists an ElicitationRun row.  The target is drawn from
    session_row.target_artifact_type / target_artifact_id if set;
    otherwise falls back to the project's PRD.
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
        run_repo = ElicitationRunRepository(self._db)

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

        # Determine target artifact type and ID
        target_type = session_row.target_artifact_type or "prd"
        target_id = session_row.target_artifact_id or ""

        target_doc = await doc_repo.get(session_row.project_id, target_type)
        target_content = target_doc.content if target_doc else ""
        if not target_id and target_doc:
            target_id = target_doc.id

        user_content = initial_input or f"Apply advanced elicitation to the {target_type}."
        if target_content:
            user_content += f"\n\n## Target Artifact ({target_type})\n\n{target_content[:6000]}"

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
                yield DocStreamToken(token=token, doc_type="elicitation")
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

        run_row = await run_repo.create(
            project_id=session_row.project_id,
            target_artifact_type=target_type,
            target_artifact_id=target_id or "unknown",
            method=_DEFAULT_METHOD,
            output=response,
            parent_session_id=session_row.id,
        )
        await run_repo.mark_complete(run_row)

        session_row.target_artifact_type = "elicitation-run"
        session_row.target_artifact_id = run_row.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type="elicitation-run", artifact_id=run_row.id)
        yield SkillComplete(
            artifacts=[{"type": "elicitation-run", "id": run_row.id}]
        )
