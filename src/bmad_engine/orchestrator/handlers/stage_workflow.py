"""Stage-based workflow handler — for skills with a prompts/ directory."""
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
from bmad_engine.orchestrator.handlers.sub_agent import run_sub_agents_parallel
from bmad_engine.orchestrator.parser import (
    ParsedOutput,
    StageInfo,
    parse_skill_output,
    parse_stages_from_skill_md,
)
from bmad_engine.orchestrator.prompts import build_stage_prompt
from bmad_engine.orchestrator.scrubber import scrub


# Skill-name → (doc_type, output_filename) for planning-document-producing workflows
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
}


class StageBasedWorkflowHandler:
    """Runs a stage-based workflow (prompts/ directory) end-to-end.

    Each stage is a single LLM call. Stages advance automatically unless the
    output contains a halt marker (user_input_required) or menu.  Sub-agents
    in the workflow's agents/ directory may be fanned out in parallel at any
    stage where the LLM's output triggers it.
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

        # --- Parse stages ---
        available_prompts = self._files.list_prompts(session_row.skill_name)
        stages = parse_stages_from_skill_md(skill_body, available_prompts)
        if not stages:
            await session_repo.mark_error(session_row, "No stages found in SKILL.md")
            yield SkillError(message="No stages found in SKILL.md")
            return

        # --- Provision PlanningDocument ---
        doc_type, doc_filename = _SKILL_DOC_MAP.get(
            session_row.skill_name, ("document", f"{session_row.skill_name}.md")
        )
        # Bug 2 fix: apply substitute_vars() so any residual {var} tokens in
        # ctx.planning_artifacts (from a pre-fix config) are resolved before storage.
        _raw_output_path = str(Path(ctx.planning_artifacts) / doc_filename)
        output_path = substitute_vars(_raw_output_path, ctx)
        planning_artifacts_dir = Path(output_path).parent
        planning_artifacts_dir.mkdir(parents=True, exist_ok=True)

        existing_doc = await doc_repo.get(session_row.project_id, doc_type)
        if existing_doc:
            # Reuse the existing planning document row regardless of status.
            # A second INSERT would hit UNIQUE(project_id, doc_type).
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

        # --- Determine starting stage ---
        start_stage_id = session_row.current_stage_id or stages[0].id
        stage_ids = [s.id for s in stages]

        # If initial input provided and no history yet, add as first user turn
        if initial_input and not conversation_history:
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=initial_input,
            )
            conversation_history.append({"role": "user", "content": initial_input})

        # --- Stage execution loop ---
        current_stage_id = start_stage_id
        sub_agent_outputs: list[str] = []  # accumulated for current stage re-runs

        while True:
            # Find the current stage definition
            current_stage = next((s for s in stages if s.id == current_stage_id), None)
            if current_stage is None:
                await session_repo.mark_error(
                    session_row, f"Unknown stage id: {current_stage_id!r}"
                )
                yield SkillError(message=f"Unknown stage: {current_stage_id!r}")
                return

            # Record current stage in DB
            session_row.current_stage_id = current_stage_id
            await session_repo.save(session_row)

            # --- Load stage content ---
            if current_stage.prompt_file == "SKILL.md":
                stage_content = skill_body
            else:
                try:
                    raw_prompt = self._files.prompt(
                        session_row.skill_name, current_stage.prompt_file
                    )
                    stage_content = substitute_vars(raw_prompt, ctx)
                except FileNotFoundError:
                    stage_content = f"[Stage prompt {current_stage.prompt_file!r} not found]"

            # --- Build prompt ---
            messages = build_stage_prompt(
                skill_body,
                stage_content,
                ctx,
                conversation_history=conversation_history or None,
                sub_agent_outputs=sub_agent_outputs or None,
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
                    yield DocStreamToken(token=token, doc_type=doc_type)
            except Exception as exc:
                await session_repo.mark_error(session_row, str(exc))
                yield SkillError(message=str(exc))
                return

            response = scrub("".join(response_chunks))

            # Save assistant turn
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="assistant",
                content=response,
                step_or_stage_id=current_stage_id,
            )
            conversation_history.append({"role": "assistant", "content": response})
            sub_agent_outputs = []  # reset after stage completes

            # --- Parse output ---
            expected = ["document_section", "fan_out_subagents"]
            parsed = parse_skill_output(response, expected=expected)

            if parsed.kind == "fan_out_subagents":
                # Fan out sub-agents, then re-run the current stage
                agent_files = parsed.subagents or []
                # Validate: only use filenames that exist
                available_agents = self._files.list_sub_agents(session_row.skill_name)
                valid_agents = [f for f in agent_files if f in available_agents]
                if not valid_agents:
                    # No valid agents listed — fall through to advance
                    pass
                else:
                    context_for_agents = "\n\n".join(
                        m["content"] for m in conversation_history
                        if m["role"] == "user"
                    )
                    agent_results = await run_sub_agents_parallel(
                        session_row.skill_name,
                        valid_agents,
                        context_for_agents,
                        self._files,
                        self._llm,
                        ctx,
                    )
                    for agent_file, agent_output in agent_results:
                        yield SubSkillInvoked(
                            parent_session_id=session_row.id,
                            sub_skill_name=agent_file,
                        )
                        yield SubSkillComplete(
                            sub_session_id=f"{session_row.id}:{agent_file}",
                            output=agent_output,
                        )
                        sub_agent_outputs.append(
                            f"### {agent_file}\n\n{agent_output}"
                        )
                    continue  # re-run current stage with sub-agent outputs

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
                    step_or_stage_id=current_stage_id,
                )
                conversation_history.append({"role": "user", "content": user_reply})
                session_row.status = "active"
                session_row.pending_question = None
                await session_repo.save(session_row)
                # Re-run the current stage with the user's reply in context
                continue

            elif parsed.kind == "menu":
                session_row.status = "suspended"
                session_row.suspended_reason = "MENU"
                session_row.pending_menu = parsed.menu
                await session_repo.save(session_row)
                yield MenuPresented(menu=parsed.menu or [])

                choice: str = await input_queue.get()
                await turn_repo.add(
                    project_id=session_row.project_id,
                    session_id=session_row.id,
                    role="user",
                    content=choice,
                    step_or_stage_id=current_stage_id,
                )
                conversation_history.append({"role": "user", "content": choice})
                session_row.status = "active"
                session_row.pending_menu = None
                await session_repo.save(session_row)
                # Re-run stage with the choice as user input
                continue

            elif parsed.kind == "skill_complete":
                # LLM explicitly signalled completion
                await self._finalize(
                    session_row, doc, response, output_path, doc_repo, session_repo
                )
                yield ArtifactCreated(artifact_type=doc_type, artifact_id=doc.id)
                yield SkillComplete(artifacts=[{"type": doc_type, "id": doc.id, "path": output_path}])
                return

            # Default (document_section / chat): advance to next stage
            next_stage_id = self._next_stage(stage_ids, current_stage_id)
            if next_stage_id is None:
                # Last stage done — finalise
                await self._finalize(
                    session_row, doc, response, output_path, doc_repo, session_repo
                )
                yield ArtifactCreated(artifact_type=doc_type, artifact_id=doc.id)
                yield SkillComplete(
                    artifacts=[{"type": doc_type, "id": doc.id, "path": output_path}]
                )
                return

            current_stage_id = next_stage_id

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _next_stage(stage_ids: list[str], current_id: str) -> str | None:
        try:
            idx = stage_ids.index(current_id)
        except ValueError:
            return None
        next_idx = idx + 1
        return stage_ids[next_idx] if next_idx < len(stage_ids) else None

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

        # Write the .md file to disk
        try:
            out = Path(output_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(final_content, encoding="utf-8")
        except OSError:
            pass  # disk write failure is non-fatal for DB

        await session_repo.mark_complete(session_row)
