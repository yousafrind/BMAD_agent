"""Tests for LLM model router."""
from __future__ import annotations

import pytest

from bmad_engine.llm.router import (
    MODEL_CHAT,
    MODEL_REASONER,
    resolve_model,
)


# Explicitly mapped chat skills
@pytest.mark.parametrize("skill", ["bmad-agent-analyst", "bmad-agent-tech-writer"])
def test_chat_skills(skill):
    assert resolve_model(skill) == MODEL_CHAT


# Explicitly mapped reasoner agent skills
@pytest.mark.parametrize("skill", [
    "bmad-agent-pm",
    "bmad-agent-architect",
    "bmad-agent-dev",
    "bmad-agent-ux-designer",
])
def test_reasoner_agent_skills(skill):
    assert resolve_model(skill) == MODEL_REASONER


# Explicitly mapped reasoner workflows
@pytest.mark.parametrize("skill", [
    "bmad-create-prd",
    "bmad-create-architecture",
    "bmad-product-brief",
    "bmad-create-epics-and-stories",
    "bmad-quick-dev",
    "bmad-sprint-planning",
    "bmad-prfaq",
])
def test_reasoner_workflows(skill):
    assert resolve_model(skill) == MODEL_REASONER


# Kind-based fallback
def test_fallback_step_workflow_gets_reasoner():
    assert resolve_model("bmad-unknown-step", skill_kind="step_workflow") == MODEL_REASONER


def test_fallback_stage_workflow_gets_reasoner():
    assert resolve_model("bmad-unknown-stage", skill_kind="stage_workflow") == MODEL_REASONER


def test_fallback_task_gets_chat():
    assert resolve_model("bmad-unknown-task", skill_kind="task") == MODEL_CHAT


def test_fallback_no_kind_gets_chat():
    assert resolve_model("bmad-completely-unknown") == MODEL_CHAT


def test_explicit_mapping_beats_kind_heuristic():
    # bmad-agent-analyst is chat, even if you pass a misleading kind
    assert resolve_model("bmad-agent-analyst", skill_kind="stage_workflow") == MODEL_CHAT
