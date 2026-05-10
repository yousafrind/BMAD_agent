"""Sprint handler — bmad-sprint-planning."""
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
    ConversationTurnRepository,
    SkillSessionRepository,
    SprintRepository,
    SprintStoryRepository,
    StoryRepository,
)
from bmad_engine.events import (
    ArtifactCreated,
    DocStreamToken,
    MenuPresented,
    SkillComplete,
    SkillError,
    UserInputRequired,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import parse_skill_output
from bmad_engine.orchestrator.prompts import build_stage_prompt
from bmad_engine.orchestrator.scrubber import scrub

_SPRINT_HEADER_RE = re.compile(
    r"(?:^|\n)#{1,2}\s+Sprint\s*(?:\d+)?[:\s]+(.+?)(?:\n|$)", re.IGNORECASE
)
_STORY_SLUG_RE = re.compile(r"^\s*[-*]\s+([a-z][a-z0-9-]{2,})\s*$", re.MULTILINE)

# A complete sprint plan has a Sprint heading and listed stories.
_SPRINT_PLAN_MIN_LENGTH = 300


def _parse_sprint_name(response: str) -> str:
    m = _SPRINT_HEADER_RE.search(response)
    return m.group(1).strip() if m else "Sprint 1"


def _parse_story_slugs(response: str) -> list[str]:
    """Extract story slug references from the LLM response."""
    return [m.group(1) for m in _STORY_SLUG_RE.finditer(response)]


def _looks_like_complete_sprint_plan(response: str) -> bool:
    """True when the response looks like a finished sprint plan.

    Requires a Sprint heading AND listed bullet items (story slugs or tasks)
    AND enough content to be more than a greeting.
    """
    has_sprint_header = bool(_SPRINT_HEADER_RE.search(response))
    has_list_items = bool(re.search(r"^\s*[-*]\s+\S", response, re.MULTILINE))
    is_substantial = len(response.strip()) >= _SPRINT_PLAN_MIN_LENGTH
    return has_sprint_header and has_list_items and is_substantial


class SprintHandler:
    """Runs bmad-sprint-planning, creating Sprint and SprintStory rows.

    The handler runs an interactive conversation loop: if the LLM asks a
    question before producing a full plan, it suspends, collects user input
    via *input_queue*, and re-runs until the LLM emits a real sprint plan.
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
        sprint_repo = SprintRepository(self._db)
        sprint_story_repo = SprintStoryRepository(self._db)
        story_repo = StoryRepository(self._db)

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

        # Build story context — inject ready/draft stories so the LLM knows
        # what is available to schedule.
        stories = await story_repo.list_for_project(session_row.project_id)
        ready_stories = [s for s in stories if s.status in ("draft", "ready")]
        story_context = "\n".join(
            f"- {s.slug}: {s.title}" for s in ready_stories
        )

        # Seed conversation history.
        conversation_history: list[dict] = []
        seed_content = initial_input or "Create a sprint plan from the available stories."
        if story_context:
            seed_content += f"\n\n## Available Stories\n\n{story_context}"
        await turn_repo.add(
            project_id=session_row.project_id,
            session_id=session_row.id,
            role="user",
            content=seed_content,
        )
        conversation_history.append({"role": "user", "content": seed_content})

        # ── Interactive conversation loop ──────────────────────────────────
        final_response: str = ""
        while True:
            messages = build_stage_prompt(
                skill_body,
                skill_body,
                ctx,
                conversation_history=conversation_history,
            )

            response_chunks: list[str] = []
            try:
                async for token in self._llm.stream(
                    messages,
                    agent_id=session_row.skill_name,
                    skill_kind="stage_workflow",
                ):
                    response_chunks.append(token)
                    yield DocStreamToken(token=token, doc_type="sprint")
            except Exception as exc:
                await session_repo.mark_error(session_row, str(exc))
                yield SkillError(message=str(exc))
                return

            response = scrub("".join(response_chunks))
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="assistant",
                content=response,
            )
            conversation_history.append({"role": "assistant", "content": response})

            parsed = parse_skill_output(response, expected=["user_input_required", "menu", "skill_complete"])

            if parsed.kind == "skill_complete" or _looks_like_complete_sprint_plan(response):
                final_response = response
                break

            if parsed.kind == "user_input_required":
                session_row.status = "suspended"
                session_row.suspended_reason = "SURFACE"
                session_row.pending_question = parsed.question
                await session_repo.save(session_row)
                yield UserInputRequired(question=parsed.question or "")

                user_reply: str = await input_queue.get()
                await turn_repo.add(
                    project_id=session_row.project_id,
                    session_id=session_row.id,
                    role="user",
                    content=user_reply,
                )
                conversation_history.append({"role": "user", "content": user_reply})
                session_row.status = "active"
                session_row.pending_question = None
                await session_repo.save(session_row)
                continue

            if parsed.kind == "menu" and parsed.menu:
                session_row.status = "suspended"
                session_row.suspended_reason = "MENU"
                session_row.pending_menu = parsed.menu
                await session_repo.save(session_row)
                yield MenuPresented(menu=parsed.menu)

                choice: str = await input_queue.get()
                await turn_repo.add(
                    project_id=session_row.project_id,
                    session_id=session_row.id,
                    role="user",
                    content=choice,
                )
                conversation_history.append({"role": "user", "content": choice})
                session_row.status = "active"
                session_row.pending_menu = None
                await session_repo.save(session_row)
                continue

            # Default: response doesn't look like a plan yet — ask for guidance.
            session_row.status = "suspended"
            session_row.suspended_reason = "SURFACE"
            await session_repo.save(session_row)
            yield UserInputRequired(
                question=(
                    "Please clarify the sprint scope — how many stories, "
                    "any specific goals or constraints?"
                )
            )
            user_reply = await input_queue.get()
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=user_reply,
            )
            conversation_history.append({"role": "user", "content": user_reply})
            session_row.status = "active"
            await session_repo.save(session_row)

        # ── Persist sprint ────────────────────────────────────────────────
        sprint_name = _parse_sprint_name(final_response)
        seq = await sprint_repo.next_sequence(session_row.project_id)

        impl_dir = Path(ctx.implementation_artifacts) if ctx.implementation_artifacts else (
            Path(ctx.planning_artifacts).parent / "implementation-artifacts"
        )
        sprint_path = str(impl_dir / f"sprint-{seq}.md")

        sprint_row = await sprint_repo.create(
            project_id=session_row.project_id,
            sequence=seq,
            name=sprint_name,
            sprint_status_yaml=final_response,
            output_path=sprint_path,
            parent_session_id=session_row.id,
        )

        try:
            Path(sprint_path).parent.mkdir(parents=True, exist_ok=True)
            Path(sprint_path).write_text(final_response, encoding="utf-8")
        except OSError:
            pass

        # Map slug references to Story rows.
        story_by_slug = {s.slug: s for s in stories}
        mentioned_slugs = _parse_story_slugs(final_response)
        created_artifacts: list[dict] = [
            {"type": "sprint", "id": sprint_row.id, "path": sprint_path}
        ]

        for seq_ss, slug in enumerate(mentioned_slugs, start=1):
            story = story_by_slug.get(slug)
            if story:
                await sprint_story_repo.add(
                    sprint_id=sprint_row.id,
                    story_id=story.id,
                    sequence=seq_ss,
                )
                created_artifacts.append({"type": "sprint-story", "story_slug": slug})

        session_row.target_artifact_type = "sprint"
        session_row.target_artifact_id = sprint_row.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type="sprint", artifact_id=sprint_row.id)
        yield SkillComplete(artifacts=created_artifacts)
