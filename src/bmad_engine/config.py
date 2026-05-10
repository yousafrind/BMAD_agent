"""Engine-level configuration.

The Engine is single-user; this layer holds no per-project state.
A future SaaS layer wraps this and adds tenancy via a separate migration.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field


class EngineConfig(BaseModel):
    """Configuration consumed by the top-level Engine class.

    storage_dir is the single root for everything the engine persists:
      {storage_dir}/engine.db                  SQLite database
      {storage_dir}/projects/{project_id}/     per-project filesystem state
    """

    storage_dir: Path = Field(..., description="Root directory for engine state.")
    llm_provider: str = Field(default="deepseek")
    llm_api_key: str | None = Field(default=None)
    llm_base_url: str | None = Field(
        default="https://api.deepseek.com",
        description="OpenAI-compatible base URL. Default points at DeepSeek.",
    )
    user_name: str | None = Field(default=None)
    communication_language: str = Field(default="English")
    document_output_language: str = Field(default="English")

    @property
    def db_path(self) -> Path:
        return self.storage_dir / "engine.db"

    @property
    def projects_dir(self) -> Path:
        return self.storage_dir / "projects"

    @property
    def db_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.db_path.as_posix()}"
