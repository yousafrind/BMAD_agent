"""Brainstorm handler — bmad-brainstorming."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from bmad_engine.bmad.frontmatter import parse_frontmatter
from bmad_engine.bmad.manifest import ManifestRegistry
from bmad_engine.bmad.skills import SkillLoader
from bmad_engine.bmad.variables import substitute_vars
from bmad_engine.db.models import Project as ProjectRow, SkillSession as SkillSessionRow
from bmad_engine.db.repositories import (
    BrainstormSessionRepository,
    ConversationTurnRepository,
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


def _extract_topic(text: str) -> str:
    """Pull the first non-empty line as topic, fallback to generic."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:120]
    return "Brainstorming session"


def _extract_ideas(text: str) -> list[dict]:
    """Extract bullet-point ideas from response as prioritized_ideas."""
    ideas = []
    for line in text.splitlines():
        m = re.match(r"^\s*[-*\d.]+\s+(.+)$", line)
        if m:
            ideas.append({"idea": m.group(1).strip()})
    return ideas[:20]


class BrainstormHandler:
    """Runs bmad-brainstorming, persisting a BrainstormSession row."""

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
        bs_repo = BrainstormSessionRepository(self._db)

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

        user_content = initial_input or "Start a brainstorming session."
        topic = _extract_topic(user_content)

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
                yield DocStreamToken(token=token, doc_type="brainstorm")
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

        ideas = _extract_ideas(response)
        bs_row = await bs_repo.create(
            project_id=session_row.project_id,
            topic=topic,
            goals=user_content[:500] if initial_input else None,
            raw_output=response,
            prioritized_ideas=ideas,
            parent_session_id=session_row.id,
        )
        await bs_repo.mark_complete(bs_row)

        session_row.target_artifact_type = "brainstorm"
        session_row.target_artifact_id = bs_row.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type="brainstorm", artifact_id=bs_row.id)
        yield SkillComplete(artifacts=[{"type": "brainstorm", "id": bs_row.id}])
