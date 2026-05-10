"""Typed event dataclasses emitted by SkillSession.run()."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DocStreamToken:
    """One streamed text token from an LLM artifact response."""
    token: str
    doc_type: str = ""
    message_id: str = ""


@dataclass
class DocSectionComplete:
    """One logical section of an artifact has been fully written."""
    section: str = ""
    doc_type: str = ""


@dataclass
class ArtifactCreated:
    """A new multi-instance artifact (Epic, Story, TechSpec) was created."""
    artifact_type: str
    artifact_id: str


@dataclass
class UserInputRequired:
    """Skill paused — needs user input to continue."""
    question: str


@dataclass
class MenuPresented:
    """Agent or workflow step presented a menu; awaiting user choice."""
    menu: list[dict]
    message_id: str = ""


@dataclass
class ConfirmRequired:
    """Skill paused for user confirmation (approve / refine)."""
    question: str
    context: str = ""


@dataclass
class SkillComplete:
    """Skill finished successfully."""
    artifacts: list[Any] = field(default_factory=list)


@dataclass
class SkillError:
    """Skill encountered an unrecoverable error."""
    message: str


@dataclass
class SubSkillInvoked:
    """Parent skill dispatched execution to a child skill."""
    parent_session_id: str
    sub_skill_name: str


@dataclass
class SubSkillComplete:
    """Child skill finished and returned to its parent."""
    sub_session_id: str
    output: str | None = None


@dataclass
class StateUpdate:
    """Ambient project/session state changed."""
    key: str
    value: Any


@dataclass
class CascadeNotice:
    """An upstream artifact change may affect downstream artifacts."""
    source_artifact_type: str
    affected_count: int


@dataclass
class PhaseAdvanced:
    """Project moved to a new BMAD methodology phase."""
    old_phase: str
    new_phase: str
