"""Agent skill handler — for bmad-agent-* skills."""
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
from bmad_engine.db.repositories import ConversationTurnRepository, SkillSessionRepository
from bmad_engine.events import (
    DocStreamToken,
    MenuPresented,
    SkillComplete,
    SkillError,
    SubSkillInvoked,
    UserInputRequired,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import parse_skill_output
from bmad_engine.orchestrator.prompts import build_agent_prompt


class AgentSkillHandler:
    """Runs a bmad-agent-* skill end-to-end.

    Yields typed events. The caller is responsible for:
      - Reading events and rendering them to the UI
      - Calling input_queue.put(choice) when MenuPresented or UserInputRequired
        is received, so the handler can resume.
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
        """Execute the agent skill, yielding events."""
        session_repo = SkillSessionRepository(self._db)
        turn_repo = ConversationTurnRepository(self._db)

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

        # --- Load and prepare SKILL.md ---
        raw_md = self._files.skill_md(session_row.skill_name)
        _, body = parse_frontmatter(raw_md)
        body = substitute_vars(body, ctx)

        # Inject persistent facts into the system context
        if activation.persistent_facts:
            facts_block = "\n".join(activation.persistent_facts)
            body = f"{body}\n\n## Persistent Context\n\n{facts_block}"

        # --- Load conversation history for resume ---
        history = await self._load_history(turn_repo, session_row.id)

        # --- Build prompt ---
        messages = build_agent_prompt(body, initial_input, ctx, history or None)

        # Save user turn if there's initial input
        if initial_input:
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=initial_input,
            )

        # --- Stream LLM response ---
        response_chunks: list[str] = []
        try:
            async for token in self._llm.stream(
                messages, agent_id=session_row.skill_name
            ):
                response_chunks.append(token)
                yield DocStreamToken(token=token)
        except Exception as exc:
            await session_repo.mark_error(session_row, str(exc))
            yield SkillError(message=str(exc))
            return

        response = "".join(response_chunks)

        # Save assistant turn
        await turn_repo.add(
            project_id=session_row.project_id,
            session_id=session_row.id,
            role="assistant",
            content=response,
        )

        # --- Parse output ---
        parsed = parse_skill_output(response, expected=["menu", "dispatch", "chat"])

        if parsed.kind == "user_input_required":
            session_row.status = "suspended"
            session_row.suspended_reason = "SURFACE"
            session_row.pending_question = parsed.question
            await session_repo.save(session_row)
            yield UserInputRequired(question=parsed.question or "")

            # Wait for caller to provide input
            user_reply: str = await input_queue.get()

            # Save user reply turn and continue (simplified: just complete)
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=user_reply,
            )
            session_row.status = "active"
            session_row.pending_question = None
            await session_repo.save(session_row)
            await session_repo.mark_complete(session_row)
            yield SkillComplete(artifacts=[])

        elif parsed.kind == "menu":
            session_row.status = "suspended"
            session_row.suspended_reason = "MENU"
            session_row.pending_menu = parsed.menu
            await session_repo.save(session_row)
            yield MenuPresented(menu=parsed.menu or [])

            # Wait for caller to provide the menu choice
            choice: str = await input_queue.get()

            target_skill = self._resolve_choice(
                session_row.skill_name, choice, parsed.menu or []
            )

            # Save user choice as a conversation turn
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=choice,
            )

            session_row.status = "active"
            session_row.pending_menu = None
            await session_repo.save(session_row)

            if target_skill:
                yield SubSkillInvoked(
                    parent_session_id=session_row.id,
                    sub_skill_name=target_skill,
                )
                # Sub-skill execution is Phase 6+ — placeholder for now
                await session_repo.mark_complete(session_row)
                yield SkillComplete(artifacts=[])
            else:
                # Unknown choice — surface the error and complete
                await session_repo.mark_error(
                    session_row, f"Unknown menu choice: {choice!r}"
                )
                yield SkillError(message=f"Unknown menu choice: {choice!r}")

        elif parsed.kind == "skill_complete":
            await session_repo.mark_complete(session_row)
            yield SkillComplete(artifacts=[])

        else:
            # chat / document_section — agent produced output, done
            await session_repo.mark_complete(session_row)
            yield SkillComplete(artifacts=[])

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _resolve_choice(
        self,
        agent_skill: str,
        choice: str,
        menu: list[dict],
    ) -> str | None:
        """Map user's input to a target skill name.

        Tries:
          1. Exact code match against parsed menu items with a 'skill' field
          2. Manifest resolve_menu_code() → reads customize.toml
        """
        choice_upper = choice.strip().upper()
        # Direct match in parsed menu (if menu items carry 'skill' field)
        for item in menu:
            if item.get("code", "").upper() == choice_upper and item.get("skill"):
                return item["skill"]
        # Fall back to manifest
        return self._manifest.resolve_menu_code(agent_skill, choice_upper)

    @staticmethod
    async def _load_history(
        turn_repo: ConversationTurnRepository,
        session_id: str,
    ) -> list[dict]:
        turns = await turn_repo.list_for_session(session_id)
        return [{"role": t.role, "content": t.content} for t in turns]
