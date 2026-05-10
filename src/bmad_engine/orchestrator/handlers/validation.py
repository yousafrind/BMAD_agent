"""Validation handler — runs validate-* skills and creates ReviewFinding rows."""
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
    ReviewFindingRepository,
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
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import parse_findings_from_response, parse_skill_output
from bmad_engine.orchestrator.prompts import build_stage_prompt

# skill_name → doc_type of the artifact being validated
_VALIDATION_TARGET_MAP: dict[str, str] = {
    "bmad-validate-prd": "prd",
    "bmad-validate-architecture": "architecture",
    "bmad-validate-ux-design": "ux-spec",
    "bmad-code-review": "prd",               # Phase 11 will refine
    "bmad-review-adversarial-general": "prd",
    "bmad-review-edge-case-hunter": "prd",
}


class ValidationHandler:
    """Runs a validation skill against an existing planning document.

    Streams the analysis, parses findings, creates ReviewFinding rows,
    and emits SkillComplete when done.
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
        finding_repo = ReviewFindingRepository(self._db)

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

        # --- Load target document ---
        target_doc_type = _VALIDATION_TARGET_MAP.get(session_row.skill_name, "prd")
        target_doc = await doc_repo.get(session_row.project_id, target_doc_type)
        target_content = target_doc.content if target_doc else ""
        target_artifact_id = target_doc.id if target_doc else None

        # --- Build context for validator ---
        user_content = initial_input or "Please validate the document provided."
        if target_content:
            user_content = (
                f"{user_content}\n\n"
                f"## Document to Validate ({target_doc_type})\n\n{target_content}"
            )

        # Build a single-stage prompt
        conversation_history: list[dict] = [{"role": "user", "content": user_content}]
        messages = build_stage_prompt(
            skill_body,
            skill_body,  # skill_md itself drives the validation instructions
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
                yield DocStreamToken(token=token, doc_type="validation")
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

        # --- Parse and persist findings ---
        findings = parse_findings_from_response(response)
        created_ids: list[str] = []
        for f in findings:
            row = await finding_repo.add(
                project_id=session_row.project_id,
                source_skill=session_row.skill_name,
                source_session_id=session_row.id,
                severity=f["severity"],
                title=f["title"],
                description=f.get("description", ""),
                target_artifact_type=target_doc_type,
                target_artifact_id=target_artifact_id,
            )
            created_ids.append(row.id)

        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(
            artifact_type="validation",
            artifact_id=session_row.id,
        )
        yield SkillComplete(
            artifacts=[
                {
                    "type": "review_findings",
                    "count": len(created_ids),
                    "ids": created_ids,
                }
            ]
        )
