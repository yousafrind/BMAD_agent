"""Tests for EngineConfig."""
from __future__ import annotations

from pathlib import Path

from bmad_engine.config import EngineConfig


def test_engine_config_paths(tmp_path: Path) -> None:
    cfg = EngineConfig(storage_dir=tmp_path)
    assert cfg.db_path == tmp_path / "engine.db"
    assert cfg.projects_dir == tmp_path / "projects"
    assert cfg.db_url.startswith("sqlite+aiosqlite:///")
    assert cfg.db_url.endswith("/engine.db")


def test_engine_config_defaults(tmp_path: Path) -> None:
    cfg = EngineConfig(storage_dir=tmp_path)
    assert cfg.llm_provider == "deepseek"
    assert cfg.llm_base_url == "https://api.deepseek.com"
    assert cfg.communication_language == "English"
    assert cfg.document_output_language == "English"
