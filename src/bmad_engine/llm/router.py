"""Skill-name → model mapping for BMAD engine LLM calls."""
from __future__ import annotations

# Analyst and tech-writer are fast/chat work — no deep reasoning needed.
_CHAT_SKILLS: frozenset[str] = frozenset({
    "bmad-agent-analyst",
    "bmad-agent-tech-writer",
})

# PM, architect, dev, UX need heavy reasoning.
_REASONER_SKILLS: frozenset[str] = frozenset({
    "bmad-agent-pm",
    "bmad-agent-architect",
    "bmad-agent-dev",
    "bmad-agent-ux-designer",
})

# Semantically complex creation workflows use reasoner.
_REASONER_WORKFLOWS: frozenset[str] = frozenset({
    "bmad-product-brief",
    "bmad-create-prd",
    "bmad-create-architecture",
    "bmad-create-ux-design",
    "bmad-create-epics-and-stories",
    "bmad-create-story",
    "bmad-prfaq",
    "bmad-quick-dev",
    "bmad-check-implementation-readiness",
    "bmad-sprint-planning",
})

MODEL_CHAT = "deepseek-v4-flash"
MODEL_REASONER = "deepseek-v4-pro"


def resolve_model(skill_name: str, skill_kind: str | None = None) -> str:
    """Return the DeepSeek model ID for *skill_name*.

    Falls back to skill_kind heuristic when the skill is not explicitly mapped:
    stage/step workflows → reasoner; tasks/agents → chat.
    """
    if skill_name in _CHAT_SKILLS:
        return MODEL_CHAT
    if skill_name in _REASONER_SKILLS:
        return MODEL_REASONER
    if skill_name in _REASONER_WORKFLOWS:
        return MODEL_REASONER
    # Heuristic for unlisted skills
    if skill_kind in ("stage_workflow", "step_workflow"):
        return MODEL_REASONER
    return MODEL_CHAT
