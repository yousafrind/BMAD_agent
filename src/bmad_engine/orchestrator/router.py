"""Skill-name → handler dispatch.

Routing priority:
  1. Deferred skills → SkillError
  2. Name-based overrides (validate-*, edit-*, project-context)
  3. Kind-based dispatch (agent, stage_workflow, step_workflow)
  4. Fallback → SkillError
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from bmad_engine.bmad.manifest import ManifestRegistry
from bmad_engine.bmad.skills import SkillLoader
from bmad_engine.db.models import Project as ProjectRow, SkillSession as SkillSessionRow
from bmad_engine.db.repositories import SkillSessionRepository
from bmad_engine.events import SkillError
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.handlers.agent_skill import AgentSkillHandler
from bmad_engine.orchestrator.handlers.brainstorm import BrainstormHandler
from bmad_engine.orchestrator.handlers.correct_course import CorrectCourseHandler
from bmad_engine.orchestrator.handlers.edit import EditHandler, _EDIT_TARGET_MAP
from bmad_engine.orchestrator.handlers.elicitation import ElicitationHandler
from bmad_engine.orchestrator.handlers.epics_stories import EpicsAndStoriesHandler, SingleStoryHandler
from bmad_engine.orchestrator.handlers.party_mode import PartyModeHandler
from bmad_engine.orchestrator.handlers.project_context import ProjectContextHandler
from bmad_engine.orchestrator.handlers.sprint import SprintHandler
from bmad_engine.orchestrator.handlers.stage_workflow import StageBasedWorkflowHandler
from bmad_engine.orchestrator.handlers.step_workflow import StepBasedWorkflowHandler
from bmad_engine.orchestrator.handlers.task_run import TaskRunHandler, _TASK_RUN_SKILLS
from bmad_engine.orchestrator.handlers.tech_spec import TechSpecHandler, _TECH_SPEC_SKILLS
from bmad_engine.orchestrator.handlers.test_arch import TestArchHandler, _TEST_ARCH_SKILLS
from bmad_engine.orchestrator.handlers.validation import ValidationHandler, _VALIDATION_TARGET_MAP


class UnknownSkillError(Exception):
    pass


class NotImplementedSkillError(Exception):
    """Raised for skills that are explicitly deferred (e.g. bmad-dev-story)."""


# Skills deferred to a future implementation phase
_DEFERRED_SKILLS: frozenset[str] = frozenset({"bmad-dev-story"})

# Skills that have dedicated name-based handlers (checked before kind dispatch)
_VALIDATION_SKILLS: frozenset[str] = frozenset(_VALIDATION_TARGET_MAP.keys())
_EDIT_SKILLS: frozenset[str] = frozenset(_EDIT_TARGET_MAP.keys())
_PROJECT_CONTEXT_SKILLS: frozenset[str] = frozenset({
    "bmad-generate-project-context",
    "bmad-document-project",
})
_EPICS_AND_STORIES_SKILLS: frozenset[str] = frozenset()  # bmad-create-epics-and-stories now routes via kind-based dispatch (StepBasedWorkflowHandler)
_SINGLE_STORY_SKILLS: frozenset[str] = frozenset({
    "bmad-create-story",
})
_ELICITATION_SKILLS: frozenset[str] = frozenset({
    "bmad-advanced-elicitation",
})
_BRAINSTORM_SKILLS: frozenset[str] = frozenset({
    "bmad-brainstorming",
})
_PARTY_MODE_SKILLS: frozenset[str] = frozenset({
    "bmad-party-mode",
})
_SPRINT_SKILLS: frozenset[str] = frozenset({
    "bmad-sprint-planning",
    "bmad-sprint-status",
})
_CORRECT_COURSE_SKILLS: frozenset[str] = frozenset({
    "bmad-correct-course",
})


def _make_handler_kwargs(db_session, files, manifest, llm, project_row) -> dict:
    return dict(
        db_session=db_session,
        files=files,
        manifest=manifest,
        llm=llm,
        project_row=project_row,
    )


async def route_skill(
    session_row: SkillSessionRow,
    initial_input: str | None,
    input_queue: asyncio.Queue,
    *,
    db_session: AsyncSession,
    files: SkillLoader,
    manifest: ManifestRegistry,
    llm: LlmClient,
    project_row: ProjectRow,
) -> AsyncIterator:
    """Dispatch *session_row* to the appropriate handler, yield its events."""
    skill_name = session_row.skill_name
    kw = _make_handler_kwargs(db_session, files, manifest, llm, project_row)

    # 1. Deferred skills
    if skill_name in _DEFERRED_SKILLS:
        yield SkillError(
            message=(
                f"{skill_name!r} is an implementation-phase skill and is not "
                "supported in this version of bmad-engine."
            )
        )
        return

    # 2. Name-based overrides — these win regardless of skill_kind
    if skill_name in _VALIDATION_SKILLS:
        handler = ValidationHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _EDIT_SKILLS:
        handler = EditHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _PROJECT_CONTEXT_SKILLS:
        handler = ProjectContextHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _EPICS_AND_STORIES_SKILLS:
        handler = EpicsAndStoriesHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _SINGLE_STORY_SKILLS:
        handler = SingleStoryHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _TECH_SPEC_SKILLS:
        handler = TechSpecHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _ELICITATION_SKILLS:
        handler = ElicitationHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _BRAINSTORM_SKILLS:
        handler = BrainstormHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _PARTY_MODE_SKILLS:
        handler = PartyModeHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _SPRINT_SKILLS:
        handler = SprintHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _CORRECT_COURSE_SKILLS:
        handler = CorrectCourseHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _TEST_ARCH_SKILLS:
        handler = TestArchHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if skill_name in _TASK_RUN_SKILLS:
        handler = TaskRunHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    # 3. Kind-based dispatch
    if session_row.skill_kind == "agent":
        handler = AgentSkillHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if session_row.skill_kind == "stage_workflow":
        handler = StageBasedWorkflowHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    if session_row.skill_kind == "step_workflow":
        handler = StepBasedWorkflowHandler(**kw)
        async for event in handler.run(session_row, initial_input, input_queue):
            yield event
        return

    # 4. Phases 9-11 add task, etc.
    yield SkillError(
        message=(
            f"No handler registered for skill {skill_name!r} "
            f"(kind={session_row.skill_kind!r}). "
            "This skill type is implemented in a later phase."
        )
    )
