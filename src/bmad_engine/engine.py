"""Top-level Engine — factory for projects, manages DB lifecycle."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from bmad_engine.bmad.installer import provision_project
from bmad_engine.config import EngineConfig
from bmad_engine.db.models import Project as ProjectRow
from bmad_engine.db.repositories import ProjectRepository
from bmad_engine.db.session import make_engine, make_session_factory
from bmad_engine.llm.client import LlmClient
from bmad_engine.project import Project


class Engine:
    """Entry point for the BMAD engine library.

    Usage::

        engine = Engine(storage_dir="/path/to/store", llm_api_key="sk-...")
        project = await engine.create_project(name="my-saas", ...)
    """

    def __init__(
        self,
        storage_dir: str | Path,
        *,
        llm_provider: str = "deepseek",
        llm_api_key: str | None = None,
        llm_base_url: str | None = "https://api.deepseek.com",
    ) -> None:
        # Resolve API key: explicit arg > DEEPSEEK_API_KEY env var > None
        resolved_api_key = llm_api_key or os.environ.get("DEEPSEEK_API_KEY") or None
        self.config = EngineConfig(
            storage_dir=Path(storage_dir),
            llm_provider=llm_provider,
            llm_api_key=resolved_api_key,
            llm_base_url=llm_base_url,
        )
        self._sqla_engine: AsyncEngine = make_engine(self.config.db_url)
        self._session_factory = make_session_factory(self._sqla_engine)
        self.llm = LlmClient(
            api_key=resolved_api_key,
            base_url=llm_base_url or "https://api.deepseek.com",
        )

    # ------------------------------------------------------------------
    # Project lifecycle
    # ------------------------------------------------------------------

    async def create_project(
        self,
        name: str,
        *,
        description: str | None = None,
        user_name: str = "user",
        communication_language: str = "English",
        document_output_language: str = "English",
        user_skill_level: str = "intermediate",
        installed_modules: list[str] | None = None,
        methodology_track: str = "full",
    ) -> Project:
        """Provision a BMAD installation and register the project in SQLite.

        Creates {storage_dir}/projects/{id}/ and runs
        `npx bmad-method install --tools claude-code ...` inside it.
        """
        if installed_modules is None:
            installed_modules = ["bmm", "tea"]

        async with self._session_factory() as session:
            repo = ProjectRepository(session)

            # Allocate the row first to get the ID for the directory path
            row = ProjectRow(
                name=name,
                description=description,
                # Paths are set after we know the ID — filled below
                bmad_skills_root="",
                bmad_meta_root="",
                output_root="",
                installed_modules=installed_modules,
                methodology_track=methodology_track,
                user_name=user_name,
                communication_language=communication_language,
                document_output_language=document_output_language,
                user_skill_level=user_skill_level,
            )
            row = await repo.add(row)
            project_root = self.config.projects_dir / row.id

            # Resolve canonical paths
            row.bmad_skills_root = str(project_root / ".claude" / "skills")
            row.bmad_meta_root = str(project_root / "_bmad")
            row.output_root = str(project_root / "_bmad-output")
            await session.flush()

            # Run the BMAD installer (blocking subprocess via executor)
            await provision_project(
                project_root,
                project_name=name,
                user_name=user_name,
                modules=installed_modules,
                communication_language=communication_language,
                document_output_language=document_output_language,
                user_skill_level=user_skill_level,
            )

            await session.commit()
            await session.refresh(row)
            return Project(row=row, engine=self)

    async def get_project(self, project_id: str) -> Project | None:
        """Return Project by UUID, or None if not found."""
        async with self._session_factory() as session:
            repo = ProjectRepository(session)
            row = await repo.get(project_id)
            if row is None:
                return None
            return Project(row=row, engine=self)

    async def get_project_by_name(self, name: str) -> Project | None:
        """Return Project by unique name, or None if not found."""
        async with self._session_factory() as session:
            repo = ProjectRepository(session)
            row = await repo.get_by_name(name)
            if row is None:
                return None
            return Project(row=row, engine=self)

    async def list_projects(self) -> Sequence[Project]:
        """Return all projects, newest first."""
        async with self._session_factory() as session:
            repo = ProjectRepository(session)
            rows = await repo.list_all()
            return [Project(row=r, engine=self) for r in rows]

    # ------------------------------------------------------------------
    # Resource management
    # ------------------------------------------------------------------

    async def close(self) -> None:
        await self.llm.close()
        await self._sqla_engine.dispose()
