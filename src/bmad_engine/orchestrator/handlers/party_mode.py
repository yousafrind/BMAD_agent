"""Party mode handler — bmad-party-mode (parallel agent perspectives)."""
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
from bmad_engine.orchestrator.handlers.sub_agent import run_sub_agents_parallel
from bmad_engine.orchestrator.prompts import build_stage_prompt

# Default agent personas when sub-agent files are absent
_FALLBACK_PERSONAS = [
    "You are a Product Manager. Respond from a user value / market fit perspective.",
    "You are a Software Architect. Respond from a technical feasibility perspective.",
    "You are a UX Designer. Respond from a user experience perspective.",
]


class PartyModeHandler:
    """Runs bmad-party-mode: invokes multiple agent sub-personas in parallel.

    If the skill has agents/ sub-agent files, those are used.  Otherwise a
    default set of three perspectives is run.  Outputs are concatenated and
    stored as a BrainstormSession row.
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

        user_content = initial_input or "Let's explore this topic from multiple perspectives."
        topic = (user_content[:120]).rstrip()

        # Stream the skill's own synthesis prompt first
        messages = build_stage_prompt(
            skill_body,
            skill_body,
            ctx,
            conversation_history=[{"role": "user", "content": user_content}],
        )

        synthesis_chunks: list[str] = []
        try:
            async for token in self._llm.stream(
                messages,
                agent_id=session_row.skill_name,
                skill_kind="stage_workflow",
            ):
                synthesis_chunks.append(token)
                yield DocStreamToken(token=token, doc_type="party-mode")
        except Exception as exc:
            await session_repo.mark_error(session_row, str(exc))
            yield SkillError(message=str(exc))
            return

        synthesis = "".join(synthesis_chunks)

        # Run sub-agent personas in parallel if available
        sub_agent_names = self._files.list_sub_agents(session_row.skill_name)
        agent_outputs: list[str] = []
        techniques: list[str] = []

        if sub_agent_names:
            try:
                agent_outputs = await run_sub_agents_parallel(
                    session_row.skill_name,
                    sub_agent_names,
                    user_content,
                    self._files,
                    self._llm,
                    ctx,
                )
                techniques = [n.replace(".md", "") for n in sub_agent_names]
            except Exception:
                pass
        else:
            # Run fallback personas in parallel
            async def _run_persona(persona: str) -> str:
                msgs = [
                    {"role": "system", "content": persona},
                    {"role": "user", "content": user_content},
                ]
                chunks: list[str] = []
                async for tok in self._llm.stream(msgs, agent_id="party-mode-persona", skill_kind="task"):
                    chunks.append(tok)
                return "".join(chunks)

            try:
                agent_outputs = list(
                    await asyncio.gather(*[_run_persona(p) for p in _FALLBACK_PERSONAS])
                )
                techniques = ["product-manager", "architect", "ux-designer"]
            except Exception:
                agent_outputs = []

        combined = synthesis
        for i, out in enumerate(agent_outputs):
            label = techniques[i] if i < len(techniques) else f"Perspective {i + 1}"
            combined += f"\n\n---\n\n### {label}\n\n{out}"

        await turn_repo.add(
            project_id=session_row.project_id,
            session_id=session_row.id,
            role="assistant",
            content=combined,
        )

        bs_row = await bs_repo.create(
            project_id=session_row.project_id,
            topic=topic,
            raw_output=combined,
            techniques_used=techniques,
            parent_session_id=session_row.id,
        )
        await bs_repo.mark_complete(bs_row)

        session_row.target_artifact_type = "brainstorm"
        session_row.target_artifact_id = bs_row.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type="brainstorm", artifact_id=bs_row.id)
        yield SkillComplete(artifacts=[{"type": "brainstorm", "id": bs_row.id}])
