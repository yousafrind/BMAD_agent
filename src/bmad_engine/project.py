"""Project — wraps a ProjectRow and exposes project-scoped operations."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from bmad_engine.bmad.manifest import ManifestRegistry, SkillInfo
from bmad_engine.db.models import Project as ProjectRow

if TYPE_CHECKING:
    from bmad_engine.engine import Engine


class Project:
    """Thin wrapper around a ProjectRow with convenience accessors."""

    def __init__(self, *, row: ProjectRow, engine: Engine) -> None:
        self._row = row
        self._engine = engine

    # ------------------------------------------------------------------
    # Identity
    # ------------------------------------------------------------------

    @property
    def id(self) -> str:
        return self._row.id

    @property
    def name(self) -> str:
        return self._row.name

    @property
    def description(self) -> str | None:
        return self._row.description

    @property
    def phase(self) -> str:
        return self._row.phase

    @property
    def methodology_track(self) -> str:
        return self._row.methodology_track

    @property
    def installed_modules(self) -> list[str]:
        return self._row.installed_modules  # type: ignore[return-value]

    @property
    def user_name(self) -> str:
        return self._row.user_name

    @property
    def communication_language(self) -> str:
        return self._row.communication_language

    @property
    def document_output_language(self) -> str:
        return self._row.document_output_language

    @property
    def user_skill_level(self) -> str:
        return self._row.user_skill_level

    # ------------------------------------------------------------------
    # Filesystem roots
    # ------------------------------------------------------------------

    @property
    def bmad_skills_root(self) -> str:
        return self._row.bmad_skills_root

    @property
    def bmad_meta_root(self) -> str:
        return self._row.bmad_meta_root

    @property
    def output_root(self) -> str:
        return self._row.output_root

    # ------------------------------------------------------------------
    # Timestamps
    # ------------------------------------------------------------------

    @property
    def created_at(self) -> datetime:
        return self._row.created_at

    @property
    def updated_at(self) -> datetime:
        return self._row.updated_at

    # ------------------------------------------------------------------
    # Skill registry
    # ------------------------------------------------------------------

    def _registry(self) -> ManifestRegistry:
        reg = ManifestRegistry(Path(self.bmad_skills_root))
        reg.load()
        return reg

    def list_skills(
        self,
        *,
        kind: str | None = None,
        phase: str | None = None,
    ) -> list[SkillInfo]:
        """Return all skills, optionally filtered by kind or phase."""
        reg = self._registry()
        if kind:
            return reg.list_skills_by_kind(kind)
        if phase:
            return reg.list_skills_by_phase(phase)
        return reg.list_all()

    def get_skill(self, skill_name: str) -> SkillInfo | None:
        return self._registry().get_skill(skill_name)

    def __repr__(self) -> str:
        return f"<Project id={self.id!r} name={self.name!r} phase={self.phase!r}>"
