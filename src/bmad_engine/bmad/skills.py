"""SkillLoader — dumb file readers for BMAD skill content.

No interpretation. The orchestrator decides what to load and when.
All methods read from {skills_root}/{skill_name}/.
"""
from __future__ import annotations

import tomllib
from pathlib import Path


class SkillLoader:
    def __init__(self, skills_root: Path) -> None:
        self.skills_root = skills_root

    # ------------------------------------------------------------------
    # Core skill files
    # ------------------------------------------------------------------

    def skill_md(self, skill_name: str) -> str:
        return (self.skills_root / skill_name / "SKILL.md").read_text(encoding="utf-8")

    def skill_md_path(self, skill_name: str) -> Path:
        return self.skills_root / skill_name / "SKILL.md"

    # ------------------------------------------------------------------
    # Step-based workflows (steps-c/)
    # ------------------------------------------------------------------

    def _steps_dir(self, skill_name: str) -> Path:
        """Return the steps directory for a skill, preferring steps-c/ over steps/."""
        canonical = self.skills_root / skill_name / "steps-c"
        if canonical.exists():
            return canonical
        alternate = self.skills_root / skill_name / "steps"
        if alternate.exists():
            return alternate
        # Default to canonical path so callers get a sensible FileNotFoundError
        return canonical

    def step(self, skill_name: str, step_filename: str) -> str:
        return (self._steps_dir(skill_name) / step_filename).read_text(encoding="utf-8")

    def step_path(self, skill_name: str, step_filename: str) -> Path:
        return self._steps_dir(skill_name) / step_filename

    def list_steps(self, skill_name: str) -> list[str]:
        steps_dir = self._steps_dir(skill_name)
        if not steps_dir.exists():
            return []
        return sorted(p.name for p in steps_dir.glob("step-*.md"))

    # ------------------------------------------------------------------
    # Stage-based workflows (prompts/)
    # ------------------------------------------------------------------

    def prompt(self, skill_name: str, prompt_filename: str) -> str:
        return (self.skills_root / skill_name / "prompts" / prompt_filename).read_text(
            encoding="utf-8"
        )

    def list_prompts(self, skill_name: str) -> list[str]:
        prompts_dir = self.skills_root / skill_name / "prompts"
        if not prompts_dir.exists():
            return []
        return sorted(p.name for p in prompts_dir.glob("*.md"))

    # ------------------------------------------------------------------
    # Sub-agents (agents/)
    # ------------------------------------------------------------------

    def sub_agent(self, skill_name: str, agent_filename: str) -> str:
        return (self.skills_root / skill_name / "agents" / agent_filename).read_text(
            encoding="utf-8"
        )

    def list_sub_agents(self, skill_name: str) -> list[str]:
        agents_dir = self.skills_root / skill_name / "agents"
        if not agents_dir.exists():
            return []
        return sorted(p.name for p in agents_dir.glob("*.md"))

    # ------------------------------------------------------------------
    # Resources and data
    # ------------------------------------------------------------------

    def resource(self, skill_name: str, resource_filename: str) -> str:
        return (self.skills_root / skill_name / "resources" / resource_filename).read_text(
            encoding="utf-8"
        )

    def data(self, skill_name: str, data_filename: str) -> str:
        return (self.skills_root / skill_name / "data" / data_filename).read_text(
            encoding="utf-8"
        )

    # ------------------------------------------------------------------
    # Customization TOML (base layer only — full merge is in customization.py)
    # ------------------------------------------------------------------

    def customize_toml(self, skill_name: str) -> dict:
        """Load the base customize.toml for a skill.

        Returns the raw parsed TOML dict, or {} if the file is absent.
        """
        path = self.skills_root / skill_name / "customize.toml"
        if not path.exists():
            return {}
        with path.open("rb") as fh:
            return tomllib.load(fh)
