"""Loader for _bmad/bmm/config.yaml (project-level BMAD config)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class BmadConfig:
    user_name: str = "user"
    user_skill_level: str = "intermediate"
    communication_language: str = "English"
    document_output_language: str = "English"
    output_folder: str = ""
    planning_artifacts: str = ""
    implementation_artifacts: str = ""
    project_knowledge: str = ""
    project_name: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, meta_root: Path) -> "BmadConfig":
        """Load config.yaml from *meta_root*/bmm/config.yaml.

        Returns a default BmadConfig when the file is absent.
        """
        config_path = meta_root / "bmm" / "config.yaml"
        if not config_path.exists():
            return cls()

        with config_path.open("r", encoding="utf-8") as fh:
            raw: dict[str, Any] = yaml.safe_load(fh) or {}

        return cls(
            user_name=raw.get("user_name", "user"),
            user_skill_level=raw.get("user_skill_level", "intermediate"),
            communication_language=raw.get("communication_language", "English"),
            document_output_language=raw.get("document_output_language", "English"),
            output_folder=raw.get("output_folder", ""),
            planning_artifacts=raw.get("planning_artifacts", ""),
            implementation_artifacts=raw.get("implementation_artifacts", ""),
            project_knowledge=raw.get("project_knowledge", ""),
            project_name=raw.get("project_name", ""),
            raw=raw,
        )
