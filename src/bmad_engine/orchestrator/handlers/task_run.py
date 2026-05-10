"""Task-run handler — lightweight one-shot skills that produce TaskRun rows."""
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
    SkillSessionRepository,
    TaskRunRepository,
)
from bmad_engine.events import (
    DocStreamToken,
    SkillComplete,
    SkillError,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.prompts import build_stage_prompt

# Skills dispatched to TaskRunHandler
_TASK_RUN_SKILLS: frozenset[str] = frozenset({
    "bmad-shard-doc",
    "bmad-index-docs",
    "bmad-editorial-review-prose",
    "bmad-editorial-review-structure",
    "bmad-distillator",
    "bmad-customize",
    "bmad-help",
    "bmad-checkpoint-preview",
    "bmad-retrospective",
    "bmad-teach-me-testing",
})


class TaskRunHandler:
    """Runs a lightweight task skill, streaming output and persisting a TaskRun row.

    Task skills produce free-form text output (guidance, sharded content,
    editorial feedback, etc.).  They do not create named artifact rows —
    their output is captured in the TaskRun record.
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
        task_repo = TaskRunRepository(self._db)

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

        user_content = initial_input or "Run this task."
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
                skill_kind="task",
            ):
                response_chunks.append(token)
                yield DocStreamToken(token=token, doc_type="task")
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

        task_row = await task_repo.create(
            project_id=session_row.project_id,
            skill_name=session_row.skill_name,
            input={"prompt": user_content[:500]},
            output=response,
            parent_session_id=session_row.id,
        )

        await session_repo.mark_complete(session_row)
        yield SkillComplete(
            artifacts=[{"type": "task-run", "id": task_row.id}]
        )
