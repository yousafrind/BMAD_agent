"""Step-based workflow handler — for skills with a steps-c/ directory."""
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
    SkillSessionRepository,
)
from bmad_engine.events import (
    ArtifactCreated,
    DocSectionComplete,
    DocStreamToken,
    MenuPresented,
    SkillComplete,
    SkillError,
    SubSkillComplete,
    SubSkillInvoked,
    UserInputRequired,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import parse_step_output
from bmad_engine.orchestrator.prompts import build_step_prompt
from bmad_engine.orchestrator.references import resolve_references
from bmad_engine.orchestrator.scrubber import extract_document_sections, scrub

# Skill-name → (doc_type, output_filename)
_SKILL_DOC_MAP: dict[str, tuple[str, str]] = {
    "bmad-product-brief": ("brief", "product-brief.md"),
    "bmad-create-prd": ("prd", "prd.md"),
    "bmad-create-architecture": ("architecture", "architecture.md"),
    "bmad-create-ux-design": ("ux-spec", "ux-spec.md"),
    "bmad-prfaq": ("prfaq", "prfaq.md"),
    "bmad-research": ("research", "research.md"),
    "bmad-domain-research": ("research", "domain-research.md"),
    "bmad-market-research": ("research", "market-research.md"),
    "bmad-technical-research": ("research", "technical-research.md"),
    "bmad-document-project": ("project-context", "project-context.md"),
    "bmad-create-epics-and-stories": ("epics", "epics.md"),
}

# Codes that mean "just continue to the next step" — no sub-skill dispatch
_CONTINUE_CODES = frozenset({"C", "CONTINUE", "NEXT"})

# Skills whose completed artifact should be parsed into Epic/Story DB rows
_EPIC_STORY_SKILLS: frozenset[str] = frozenset({
    "bmad-create-epics-and-stories",
})


class StepBasedWorkflowHandler:
    """Runs a step-based workflow (steps-c/ directory) end-to-end.

    Each step is a single just-in-time LLM call.  Steps accumulate document
    sections into the artifact content.  When a step response ends with a
    menu, the user's choice is acted on: [C] advances, [A]/[P] emit a
    sub-skill notice (full execution deferred to Phase 10), then advance.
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

        # --- Discover steps ---
        steps = self._files.list_steps(session_row.skill_name)
        if not steps:
            await session_repo.mark_error(session_row, "No steps found in steps-c/")
            yield SkillError(message="No steps found in steps-c/")
            return

        # --- Load all available planning docs as upstream context ---
        # Step-based workflows run without file system access; inject every
        # completed/approved planning document into the prompt so the LLM never
        # has to ask "where is prd.md?" — it's already in context.
        _UPSTREAM_DOC_TYPES = [
            ("brief", "Product Brief"),
            ("prd", "Product Requirements Document (PRD)"),
            ("architecture", "Architecture Document"),
            ("ux-spec", "UX Design Document"),
            ("research", "Research"),
        ]
        _upstream_parts: list[str] = []
        for _dtype, _label in _UPSTREAM_DOC_TYPES:
            _d = await doc_repo.get(session_row.project_id, _dtype)
            if _d and _d.status in ("complete", "approved") and _d.content:
                _upstream_parts.append(f"### {_label}\n\n{_d.content}")
        upstream_context: str | None = (
            "\n\n---\n\n".join(_upstream_parts) if _upstream_parts else None
        )

        # --- Provision PlanningDocument ---
        doc_type, doc_filename = _SKILL_DOC_MAP.get(
            session_row.skill_name, ("document", f"{session_row.skill_name}.md")
        )
        # Bug 2 fix: apply substitute_vars() to the output path so any
        # residual {var} tokens (e.g. from a pre-fix DB record) are resolved
        # before the path is stored.
        _raw_output_path = str(Path(ctx.planning_artifacts) / doc_filename)
        output_path = substitute_vars(_raw_output_path, ctx)
        planning_artifacts_dir = Path(output_path).parent
        planning_artifacts_dir.mkdir(parents=True, exist_ok=True)

        existing_doc = await doc_repo.get(session_row.project_id, doc_type)
        if existing_doc:
            # Reuse the existing planning document row regardless of status.
            # Trying to create a second row hits the UNIQUE(project_id, doc_type)
            # constraint.  The content will be overwritten as the workflow runs.
            doc = existing_doc
        else:
            doc = await doc_repo.create(
                project_id=session_row.project_id,
                doc_type=doc_type,
                output_path=output_path,
            )

        session_row.target_artifact_type = doc_type
        session_row.target_artifact_id = doc.id
        await session_repo.save(session_row)

        # --- Resume: load existing conversation history ---
        existing_turns = await turn_repo.list_for_session(session_row.id)
        conversation_history: list[dict] = [
            {"role": t.role, "content": t.content} for t in existing_turns
        ]

        # --- Accumulated artifact content ---
        accumulated_sections: list[str] = []

        # --- Determine starting step ---
        start_step_id = session_row.current_step_id or steps[0]

        # If initial input provided and no history yet, add as first user turn
        if initial_input and not conversation_history:
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=initial_input,
            )
            conversation_history.append({"role": "user", "content": initial_input})

        # --- Step execution loop ---
        current_step_id = start_step_id

        while True:
            if current_step_id not in steps:
                await session_repo.mark_error(
                    session_row, f"Unknown step id: {current_step_id!r}"
                )
                yield SkillError(message=f"Unknown step: {current_step_id!r}")
                return

            # Record current step in DB
            session_row.current_step_id = current_step_id
            await session_repo.save(session_row)

            # --- Load step content (just-in-time) ---
            try:
                raw_step = self._files.step(session_row.skill_name, current_step_id)
                step_content = substitute_vars(raw_step, ctx)
                step_content = resolve_references(
                    step_content, session_row.skill_name, self._files, ctx
                )
            except FileNotFoundError:
                step_content = f"[Step {current_step_id!r} not found]"

            # --- Build prompt ---
            messages = build_step_prompt(
                skill_body,
                step_content,
                ctx,
                conversation_history=conversation_history or None,
                upstream_context=upstream_context,
            )

            # --- Stream LLM response ---
            response_chunks: list[str] = []
            try:
                async for token in self._llm.stream(
                    messages,
                    agent_id=session_row.skill_name,
                    skill_kind="step_workflow",
                ):
                    response_chunks.append(token)
                    yield DocStreamToken(token=token, doc_type=doc_type)
            except Exception as exc:
                await session_repo.mark_error(session_row, str(exc))
                yield SkillError(message=str(exc))
                return

            # ── Two-channel split ──────────────────────────────────────────
            # document_content : text inside <document_section> tags → file
            # conversation_text: everything else → terminal + history
            raw_response = "".join(response_chunks)
            document_content, conversation_text = extract_document_sections(raw_response)
            response = scrub(conversation_text)  # cleaned conversation

            # Save assistant turn (conversation only — not the doc content)
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="assistant",
                content=response,
                step_or_stage_id=current_step_id,
            )
            conversation_history.append({"role": "assistant", "content": response})

            # Accumulate document sections into the artifact
            if document_content:
                accumulated_sections.append(document_content)
                yield DocSectionComplete(section=current_step_id, doc_type=doc_type)
                running_content = "\n\n".join(accumulated_sections)
                await doc_repo.update_content(doc, running_content)

            # ── Parse conversation for control signals ─────────────────────
            parsed = parse_step_output(response)

            if parsed.kind == "skill_complete":
                final_content = "\n\n".join(accumulated_sections)
                await self._finalize(
                    session_row, doc, final_content, output_path, doc_repo, session_repo
                )
                if session_row.skill_name in _EPIC_STORY_SKILLS:
                    await self._extract_epics_and_stories(session_row, final_content)
                yield ArtifactCreated(artifact_type=doc_type, artifact_id=doc.id)
                yield SkillComplete(
                    artifacts=[{"type": doc_type, "id": doc.id, "path": output_path}]
                )
                return

            elif parsed.kind == "user_input_required":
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
                    step_or_stage_id=current_step_id,
                )
                conversation_history.append({"role": "user", "content": user_reply})
                session_row.status = "active"
                session_row.pending_question = None
                await session_repo.save(session_row)
                # Re-run current step with user reply in context
                continue

            if parsed.has_menu and parsed.menu:
                # Present the menu; user picks [C] to advance or [A]/[P] to sub-dispatch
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
                    step_or_stage_id=current_step_id,
                )
                conversation_history.append({"role": "user", "content": choice})
                session_row.status = "active"
                session_row.pending_menu = None
                await session_repo.save(session_row)

                choice_upper = choice.strip().upper()
                if choice_upper not in _CONTINUE_CODES:
                    # For well-known sub-skill codes, emit stub events then advance.
                    # For any other choice (e.g. [A]/[B]/[C] clarification menus),
                    # re-run the current step with the user's reply in context so the
                    # LLM can act on it — do NOT advance.
                    sub_skill_map = {
                        "A": "bmad-advanced-elicitation",
                        "P": "bmad-party-mode",
                    }
                    target = sub_skill_map.get(choice_upper)
                    if target:
                        yield SubSkillInvoked(
                            parent_session_id=session_row.id,
                            sub_skill_name=target,
                        )
                        yield SubSkillComplete(
                            sub_session_id=f"{session_row.id}:{target}",
                            output=f"[{target} not yet implemented — continuing]",
                        )
                        # Sub-skill invoked — advance past this step
                    else:
                        # Generic clarification choice — re-run current step
                        continue
                # [C]/CONTINUE/NEXT → fall through to advance to next step

            # --- Advance to next step ---
            next_step = self._next_step(steps, current_step_id)
            if next_step is None:
                # Last step done — finalise
                final_content = "\n\n".join(accumulated_sections)
                await self._finalize(
                    session_row, doc, final_content, output_path, doc_repo, session_repo
                )
                if session_row.skill_name in _EPIC_STORY_SKILLS:
                    await self._extract_epics_and_stories(session_row, final_content)
                yield ArtifactCreated(artifact_type=doc_type, artifact_id=doc.id)
                yield SkillComplete(
                    artifacts=[{"type": doc_type, "id": doc.id, "path": output_path}]
                )
                return

            current_step_id = next_step

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _next_step(steps: list[str], current_id: str) -> str | None:
        try:
            idx = steps.index(current_id)
        except ValueError:
            return None
        next_idx = idx + 1
        return steps[next_idx] if next_idx < len(steps) else None

    @staticmethod
    async def _finalize(
        session_row: SkillSessionRow,
        doc,
        final_content: str,
        output_path: str,
        doc_repo: PlanningDocumentRepository,
        session_repo: SkillSessionRepository,
    ) -> None:
        """Persist the final artifact content to DB and disk."""
        await doc_repo.update_content(doc, final_content)
        await doc_repo.mark_complete(doc)

        try:
            out = Path(output_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(final_content, encoding="utf-8")
        except OSError:
            pass  # disk write failure is non-fatal for DB

        await session_repo.mark_complete(session_row)

    async def _extract_epics_and_stories(
        self,
        session_row: SkillSessionRow,
        doc_content: str,
    ) -> None:
        """Parse accumulated doc content into Epic and Story DB rows.

        Called after finalization for skills in _EPIC_STORY_SKILLS.
        Non-fatal: any error is silently swallowed so the SkillComplete
        event always reaches the caller.
        """
        from bmad_engine.db.repositories import EpicRepository, StoryRepository
        from bmad_engine.orchestrator.parser import parse_epics_and_stories_from_response

        try:
            epic_data_list = parse_epics_and_stories_from_response(doc_content)
            if not epic_data_list:
                return

            epic_repo = EpicRepository(self._db)
            story_repo = StoryRepository(self._db)

            # Resolve implementation artifacts directory (same logic as EpicsAndStoriesHandler)
            from bmad_engine.bmad.config import BmadConfig
            from pathlib import Path as _Path
            meta_root = _Path(self._project.bmad_meta_root)
            config = BmadConfig.load(meta_root)
            impl_artifacts = config.implementation_artifacts or str(
                _Path(self._project.output_root) / "implementation-artifacts"
            )
            epics_dir = _Path(impl_artifacts) / "epics"
            stories_dir = _Path(impl_artifacts) / "stories"
            try:
                epics_dir.mkdir(parents=True, exist_ok=True)
                stories_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

            seen_slugs: set[str] = set()
            story_seq_counter = await story_repo.next_sequence(session_row.project_id)

            for epic_data in epic_data_list:
                epic_slug_base = epic_data["slug"]
                epic_slug = epic_slug_base
                counter = 2
                while epic_slug in seen_slugs:
                    epic_slug = f"{epic_slug_base}-{counter}"
                    counter += 1
                seen_slugs.add(epic_slug)

                epic_seq = await epic_repo.next_sequence(session_row.project_id)
                epic_path = str(epics_dir / f"epic-{epic_slug}.md")

                epic_row = await epic_repo.create(
                    project_id=session_row.project_id,
                    slug=epic_slug,
                    sequence=epic_seq,
                    name=epic_data["title"],
                    description=epic_data.get("description", ""),
                    content=epic_data.get("description", ""),
                    output_path=epic_path,
                    parent_session_id=session_row.id,
                )

                try:
                    _Path(epic_path).write_text(
                        f"# Epic: {epic_data['title']}\n\n{epic_data.get('description', '')}\n",
                        encoding="utf-8",
                    )
                except OSError:
                    pass

                story_seen: set[str] = set()
                for story_data in epic_data.get("stories", []):
                    s_slug_base = story_data["slug"]
                    s_slug = s_slug_base
                    sc = 2
                    while s_slug in story_seen or s_slug in seen_slugs:
                        s_slug = f"{s_slug_base}-{sc}"
                        sc += 1
                    story_seen.add(s_slug)

                    combined_slug = f"{epic_slug}-{s_slug}"
                    story_path = str(stories_dir / f"{combined_slug}.md")

                    await story_repo.create(
                        project_id=session_row.project_id,
                        epic_id=epic_row.id,
                        slug=combined_slug,
                        sequence=story_seq_counter,
                        title=story_data["title"],
                        content=story_data.get("content", ""),
                        acceptance_criteria=story_data.get("acceptance_criteria", []),
                        output_path=story_path,
                        parent_session_id=session_row.id,
                    )
                    story_seq_counter += 1

                    try:
                        _Path(story_path).write_text(
                            story_data.get("content", ""), encoding="utf-8"
                        )
                    except OSError:
                        pass

        except Exception:
            pass  # extraction failure must never abort the completed workflow
