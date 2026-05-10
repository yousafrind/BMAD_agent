"""Epics and stories handlers — multi-instance artifact creation."""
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
    EpicRepository,
    PlanningDocumentRepository,
    SkillSessionRepository,
    StoryRepository,
)
from bmad_engine.events import (
    ArtifactCreated,
    DocStreamToken,
    SkillComplete,
    SkillError,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import (
    parse_epics_and_stories_from_response,
    parse_single_story_from_response,
)
from bmad_engine.orchestrator.prompts import build_stage_prompt


def _slugify_unique(base: str, seen: set[str]) -> str:
    """Return base slug, appending -2/-3/... if already in seen."""
    slug = base
    counter = 2
    while slug in seen:
        slug = f"{base}-{counter}"
        counter += 1
    seen.add(slug)
    return slug


class EpicsAndStoriesHandler:
    """Runs bmad-create-epics-and-stories, producing Epic + Story rows.

    Streams the full LLM output, then bulk-parses it into structured
    epics/stories and persists each as its own DB row and markdown file.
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
        epic_repo = EpicRepository(self._db)
        story_repo = StoryRepository(self._db)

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

        # --- Build context from existing planning docs ---
        planning_docs = await doc_repo.list_for_project(session_row.project_id)
        seen_types: set[str] = set()
        context_parts: list[str] = []
        for doc in planning_docs:
            if doc.doc_type in seen_types or not doc.content:
                continue
            seen_types.add(doc.doc_type)
            context_parts.append(f"## {doc.doc_type.upper()}\n\n{doc.content[:4000]}")

        user_content = initial_input or "Create epics and stories based on the project artifacts."
        if context_parts:
            user_content += "\n\n" + "\n\n---\n\n".join(context_parts)

        messages = build_stage_prompt(
            skill_body,
            skill_body,
            ctx,
            conversation_history=[{"role": "user", "content": user_content}],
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
                yield DocStreamToken(token=token, doc_type="epics-stories")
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

        # --- Parse and persist all epics and stories ---
        impl_dir = Path(ctx.implementation_artifacts) if ctx.implementation_artifacts else (
            Path(ctx.planning_artifacts).parent / "implementation-artifacts"
        )
        epics_dir = impl_dir / "epics"
        stories_dir = impl_dir / "stories"
        try:
            epics_dir.mkdir(parents=True, exist_ok=True)
            stories_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        epic_data_list = parse_epics_and_stories_from_response(response)
        seen_slugs: set[str] = set()
        story_seq_counter = await story_repo.next_sequence(session_row.project_id)

        created_artifacts: list[dict] = []

        for epic_seq, epic_data in enumerate(epic_data_list, start=1):
            epic_seq_abs = (await epic_repo.next_sequence(session_row.project_id))
            epic_slug = _slugify_unique(epic_data["slug"], seen_slugs)
            epic_path = str(epics_dir / f"epic-{epic_slug}.md")

            epic_row = await epic_repo.create(
                project_id=session_row.project_id,
                slug=epic_slug,
                sequence=epic_seq_abs,
                name=epic_data["title"],
                description=epic_data.get("description", ""),
                content=epic_data.get("description", ""),
                output_path=epic_path,
                parent_session_id=session_row.id,
            )

            # Write epic file
            try:
                Path(epic_path).write_text(
                    f"# Epic: {epic_data['title']}\n\n{epic_data.get('description','')}\n",
                    encoding="utf-8",
                )
            except OSError:
                pass

            yield ArtifactCreated(artifact_type="epic", artifact_id=epic_row.id)
            created_artifacts.append({"type": "epic", "id": epic_row.id, "slug": epic_slug})

            # Stories within this epic
            story_seen_slugs: set[str] = set()
            for story_data in epic_data.get("stories", []):
                s_slug = _slugify_unique(
                    story_data["slug"],
                    story_seen_slugs | seen_slugs,
                )
                story_seen_slugs.add(s_slug)
                story_path = str(stories_dir / f"{epic_slug}-{s_slug}.md")

                story_row = await story_repo.create(
                    project_id=session_row.project_id,
                    epic_id=epic_row.id,
                    slug=f"{epic_slug}-{s_slug}",
                    sequence=story_seq_counter,
                    title=story_data["title"],
                    content=story_data.get("content", ""),
                    acceptance_criteria=story_data.get("acceptance_criteria", []),
                    output_path=story_path,
                    parent_session_id=session_row.id,
                )
                story_seq_counter += 1

                try:
                    Path(story_path).write_text(
                        story_data.get("content", ""), encoding="utf-8"
                    )
                except OSError:
                    pass

                yield ArtifactCreated(artifact_type="story", artifact_id=story_row.id)
                created_artifacts.append(
                    {"type": "story", "id": story_row.id, "slug": f"{epic_slug}-{s_slug}"}
                )

        await session_repo.mark_complete(session_row)
        yield SkillComplete(artifacts=created_artifacts)


class SingleStoryHandler:
    """Runs bmad-create-story, producing a single Story row."""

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

        user_content = initial_input or "Create a user story."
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
                yield DocStreamToken(token=token, doc_type="story")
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

        story_data = parse_single_story_from_response(response)

        impl_dir = Path(ctx.implementation_artifacts) if ctx.implementation_artifacts else (
            Path(ctx.planning_artifacts).parent / "implementation-artifacts"
        )
        stories_dir = impl_dir / "stories"
        try:
            stories_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        seq = await story_repo.next_sequence(session_row.project_id)
        story_path = str(stories_dir / f"{story_data['slug']}.md")

        story_row = await story_repo.create(
            project_id=session_row.project_id,
            slug=story_data["slug"],
            sequence=seq,
            title=story_data["title"],
            content=story_data["content"],
            acceptance_criteria=story_data.get("acceptance_criteria", []),
            output_path=story_path,
            parent_session_id=session_row.id,
        )

        try:
            Path(story_path).write_text(story_data["content"], encoding="utf-8")
        except OSError:
            pass

        session_row.target_artifact_type = "story"
        session_row.target_artifact_id = story_row.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type="story", artifact_id=story_row.id)
        yield SkillComplete(
            artifacts=[{"type": "story", "id": story_row.id, "path": story_path}]
        )
