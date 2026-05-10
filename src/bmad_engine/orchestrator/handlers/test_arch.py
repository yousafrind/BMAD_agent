"""Test architecture handler — all bmad-testarch-* and bmad-tea skills."""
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
    TestArchDocumentRepository,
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

# Skills handled by TestArchHandler
_TEST_ARCH_SKILLS: frozenset[str] = frozenset({
    "bmad-tea",
    "bmad-testarch-atdd",
    "bmad-testarch-automate",
    "bmad-testarch-ci",
    "bmad-testarch-framework",
    "bmad-testarch-nfr",
    "bmad-testarch-test-design",
    "bmad-testarch-test-review",
    "bmad-testarch-trace",
    "bmad-qa-generate-e2e-tests",
})

# skill_name → doc_type stored in TestArchitectureDocument
_SKILL_TO_DOC_TYPE: dict[str, str] = {
    "bmad-tea": "test-strategy",
    "bmad-testarch-atdd": "atdd-spec",
    "bmad-testarch-automate": "automate",
    "bmad-testarch-ci": "ci-config",
    "bmad-testarch-framework": "framework",
    "bmad-testarch-nfr": "nfr",
    "bmad-testarch-test-design": "test-design",
    "bmad-testarch-test-review": "test-review",
    "bmad-testarch-trace": "trace",
    "bmad-qa-generate-e2e-tests": "e2e-tests",
}


class TestArchHandler:
    """Runs a TEA / test-architecture skill, producing a TestArchitectureDocument row.

    Injects existing planning docs as context so the LLM can align the
    test architecture with the product/technical decisions already made.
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
        arch_repo = TestArchDocumentRepository(self._db)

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

        # Inject planning docs as context (truncated)
        planning_docs = await doc_repo.list_for_project(session_row.project_id)
        seen: set[str] = set()
        context_parts: list[str] = []
        for doc in planning_docs:
            if doc.doc_type in seen or not doc.content:
                continue
            seen.add(doc.doc_type)
            context_parts.append(f"## {doc.doc_type.upper()}\n\n{doc.content[:3000]}")

        user_content = initial_input or "Create the test architecture document."
        if context_parts:
            user_content += "\n\n" + "\n\n---\n\n".join(context_parts)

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
                yield DocStreamToken(token=token, doc_type="test-arch")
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

        doc_type = _SKILL_TO_DOC_TYPE.get(session_row.skill_name, "test-arch")

        test_dir = Path(ctx.planning_artifacts).parent / "test-artifacts"
        try:
            test_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        output_path = str(test_dir / f"{doc_type}.md")

        arch_doc = await arch_repo.create(
            project_id=session_row.project_id,
            doc_type=doc_type,
            content=response,
            output_path=output_path,
            parent_session_id=session_row.id,
        )

        try:
            Path(output_path).write_text(response, encoding="utf-8")
        except OSError:
            pass

        session_row.target_artifact_type = "test-arch"
        session_row.target_artifact_id = arch_doc.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type="test-arch", artifact_id=arch_doc.id)
        yield SkillComplete(
            artifacts=[{"type": "test-arch", "id": arch_doc.id, "doc_type": doc_type, "path": output_path}]
        )
