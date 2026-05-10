"""Edit handler — runs edit-* skills to revise existing planning documents."""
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
    SkillComplete,
    SkillError,
    UserInputRequired,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.cascade.engine import evaluate_cascade
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import parse_skill_output
from bmad_engine.orchestrator.prompts import build_stage_prompt

# skill_name → doc_type of the artifact being edited
_EDIT_TARGET_MAP: dict[str, str] = {
    "bmad-edit-prd": "prd",
    "bmad-edit-architecture": "architecture",
    "bmad-edit-ux-design": "ux-spec",
    "bmad-edit-brief": "brief",
}


class EditHandler:
    """Runs an edit skill against an existing planning document.

    Loads the current document content, includes it in the prompt, streams
    the LLM's revised version, then persists a new version (version+1) to
    preserve history.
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

        # --- Load existing document ---
        target_doc_type = _EDIT_TARGET_MAP.get(
            session_row.skill_name, "document"
        )
        existing_doc = await doc_repo.get(session_row.project_id, target_doc_type)
        if existing_doc is None:
            await session_repo.mark_error(
                session_row,
                f"No existing {target_doc_type!r} document found to edit.",
            )
            yield SkillError(
                message=f"No existing {target_doc_type!r} document found to edit."
            )
            return

        existing_content = existing_doc.content

        # --- Build prompt: edit instructions + current document ---
        edit_request = initial_input or "Please revise the document as instructed."
        stage_content = (
            f"{skill_body}\n\n"
            f"## Current Document\n\n{existing_content}"
        )
        conversation_history: list[dict] = [{"role": "user", "content": edit_request}]
        messages = build_stage_prompt(
            skill_body,
            stage_content,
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
                yield DocStreamToken(token=token, doc_type=target_doc_type)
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

        # --- Persist new version ---
        new_doc = await doc_repo.create_new_version(existing_doc, response)

        # Write revised file to disk
        try:
            out = Path(existing_doc.output_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(response, encoding="utf-8")
        except OSError:
            pass

        session_row.target_artifact_type = target_doc_type
        session_row.target_artifact_id = new_doc.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type=target_doc_type, artifact_id=new_doc.id)

        # Cascade downstream artifacts (best-effort — never fails the edit)
        try:
            async for notice in evaluate_cascade(
                session_row.project_id, target_doc_type, self._db
            ):
                yield notice
        except Exception:
            pass

        yield SkillComplete(
            artifacts=[
                {
                    "type": target_doc_type,
                    "id": new_doc.id,
                    "version": new_doc.version,
                    "path": existing_doc.output_path,
                }
            ]
        )
