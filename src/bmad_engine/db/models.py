"""SQLAlchemy models for the BMAD engine (v6.6.0 spec).

All 17 tables are defined here. UUID primary keys are stored as String(36) so
the schema runs identically on SQLite (development) and Postgres (future SaaS
layer). JSON columns rely on SQLAlchemy's portable JSON type. created_at and
updated_at are populated by the database via server defaults and onupdate.

NO `tenant_id` / `org_id` / `user_id` columns. The engine is single-user. The
future SaaS layer adds tenancy via a separate Alembic migration.
"""
import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """Declarative base for every engine table."""


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bmad_skills_root: Mapped[str] = mapped_column(String(1024), nullable=False)
    bmad_meta_root: Mapped[str] = mapped_column(String(1024), nullable=False)
    output_root: Mapped[str] = mapped_column(String(1024), nullable=False)
    installed_modules: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    methodology_track: Mapped[str] = mapped_column(String(32), nullable=False)
    phase: Mapped[str] = mapped_column(String(32), nullable=False, default="analysis")
    user_name: Mapped[str] = mapped_column(String(255), nullable=False)
    communication_language: Mapped[str] = mapped_column(
        String(64), nullable=False, default="English"
    )
    document_output_language: Mapped[str] = mapped_column(
        String(64), nullable=False, default="English"
    )
    user_skill_level: Mapped[str] = mapped_column(
        String(32), nullable=False, default="intermediate"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# ---------------------------------------------------------------------------
# Skill sessions & conversation
# ---------------------------------------------------------------------------


class SkillSession(Base):
    __tablename__ = "skill_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    skill_name: Mapped[str] = mapped_column(String(128), nullable=False)
    skill_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    current_step_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    current_stage_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    target_artifact_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    target_artifact_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    resolved_customization: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    suspended_reason: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    pending_question: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pending_menu: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_skill_sessions_project_status", "project_id", "status"),
        Index("ix_skill_sessions_parent", "parent_session_id"),
    )


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    step_or_stage_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    # 'metadata' is reserved on DeclarativeBase; alias the column on disk.
    meta: Mapped[Optional[dict]] = mapped_column("metadata", JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_conversation_turns_session_created", "session_id", "created_at"),
    )


# ---------------------------------------------------------------------------
# Singleton governing artifacts
# ---------------------------------------------------------------------------


class ProjectContext(Base):
    __tablename__ = "project_contexts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_user_authored: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_edited_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# ---------------------------------------------------------------------------
# Singleton planning artifacts
# ---------------------------------------------------------------------------


class PlanningDocument(Base):
    __tablename__ = "planning_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    doc_type: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    upstream_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "project_id", "doc_type", "version", name="uq_planning_documents_pdv"
        ),
        Index("ix_planning_documents_project_type", "project_id", "doc_type"),
    )


class PlanningDocumentDiff(Base):
    __tablename__ = "planning_document_diffs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    doc_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("planning_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_version: Mapped[int] = mapped_column(Integer, nullable=False)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    diff_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    changed_by: Mapped[str] = mapped_column(String(16), nullable=False)
    changed_section: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    cascade_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_planning_document_diffs_doc", "doc_id"),
    )


# ---------------------------------------------------------------------------
# Multi-instance artifacts
# ---------------------------------------------------------------------------


class Epic(Base):
    __tablename__ = "epics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    upstream_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint("project_id", "slug", name="uq_epics_project_slug"),
        Index("ix_epics_project_sequence", "project_id", "sequence"),
    )


class Story(Base):
    __tablename__ = "stories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    epic_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("epics.id", ondelete="SET NULL"), nullable=True
    )
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    acceptance_criteria: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    implementation_tasks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    upstream_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint("project_id", "slug", name="uq_stories_project_slug"),
        Index("ix_stories_project_status", "project_id", "status"),
        Index("ix_stories_epic", "epic_id"),
    )


class TechSpec(Base):
    __tablename__ = "tech_specs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    escalated_to: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("planning_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    output_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint("project_id", "slug", name="uq_tech_specs_project_slug"),
    )


# ---------------------------------------------------------------------------
# Process state
# ---------------------------------------------------------------------------


class Sprint(Base):
    __tablename__ = "sprints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="planning")
    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    sprint_status_yaml: Mapped[str] = mapped_column(Text, nullable=False, default="")
    output_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_sprints_project_sequence", "project_id", "sequence"),
    )


class SprintStory(Base):
    __tablename__ = "sprint_stories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    sprint_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sprints.id", ondelete="CASCADE"), nullable=False
    )
    story_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stories.id", ondelete="CASCADE"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="planned")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint("sprint_id", "story_id", name="uq_sprint_stories_sprint_story"),
    )


# ---------------------------------------------------------------------------
# Test architecture (TEA module)
# ---------------------------------------------------------------------------


class TestArchitectureDocument(Base):
    __tablename__ = "test_architecture_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    doc_type: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    upstream_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "project_id", "doc_type", "version", name="uq_test_arch_pdv"
        ),
    )


# ---------------------------------------------------------------------------
# Findings & events
# ---------------------------------------------------------------------------


class ReviewFinding(Base):
    __tablename__ = "review_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    source_skill: Mapped[str] = mapped_column(String(128), nullable=False)
    source_session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    file_ref: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    target_artifact_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    target_artifact_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    found_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_review_findings_project_status", "project_id", "status"),
    )


class ElicitationRun(Base):
    __tablename__ = "elicitation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    target_artifact_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_artifact_id: Mapped[str] = mapped_column(String(36), nullable=False)
    target_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    method: Mapped[str] = mapped_column(String(64), nullable=False)
    output: Mapped[str] = mapped_column(Text, nullable=False, default="")
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class BrainstormSession(Base):
    __tablename__ = "brainstorm_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    topic: Mapped[str] = mapped_column(String(512), nullable=False)
    goals: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    constraints: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    techniques_used: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    raw_output: Mapped[str] = mapped_column(Text, nullable=False, default="")
    prioritized_ideas: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class TaskRun(Base):
    __tablename__ = "task_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    skill_name: Mapped[str] = mapped_column(String(128), nullable=False)
    input: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parent_session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# Handoff
# ---------------------------------------------------------------------------


class HandoffPackage(Base):
    __tablename__ = "handoff_packages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="building")
    readiness_decision: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    readiness_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    artifact_count: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    download_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("project_id", "version", name="uq_handoff_packages_pv"),
    )


__all__ = [
    "Base",
    "Project",
    "SkillSession",
    "ConversationTurn",
    "ProjectContext",
    "PlanningDocument",
    "PlanningDocumentDiff",
    "Epic",
    "Story",
    "TechSpec",
    "Sprint",
    "SprintStory",
    "TestArchitectureDocument",
    "ReviewFinding",
    "ElicitationRun",
    "BrainstormSession",
    "TaskRun",
    "HandoffPackage",
]
