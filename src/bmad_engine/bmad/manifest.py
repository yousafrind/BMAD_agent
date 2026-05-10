"""ManifestRegistry — walks .claude/skills/, builds the capability graph.

This is the single source of truth for which skills exist, what they do,
and how they relate to each other via after/before dependency declarations.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from bmad_engine.bmad.frontmatter import parse_frontmatter


@dataclass
class CapabilityInfo:
    skill_name: str
    module_code: str
    capability_name: str
    menu_code: str | None
    phase: str | None
    after: list[str]
    before: list[str]
    is_required: bool
    supports_headless: bool
    output_location: str | None


@dataclass
class SkillInfo:
    name: str
    kind: str          # 'agent' | 'step_workflow' | 'stage_workflow' | 'task'
    description: str
    root: Path
    capability: CapabilityInfo | None = None
    steps: list[str] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)
    sub_agents: list[str] = field(default_factory=list)


class ManifestRegistry:
    def __init__(self, skills_root: Path) -> None:
        self.skills_root = skills_root
        self._skills: dict[str, SkillInfo] = {}
        # Maps capability short-name → skill_name (for dependency resolution)
        self._cap_name_to_skill: dict[str, str] = {}
        # Dependency graph: skill_name → list of skill_names that must run before it
        self._dependencies: dict[str, list[str]] = {}
        # Reverse: skill_name → list of skill_names that depend on it
        self._dependents: dict[str, list[str]] = {}

    # ------------------------------------------------------------------
    # Load
    # ------------------------------------------------------------------

    def load(self) -> None:
        """Walk all skills, parse manifests, build graph. Synchronous."""
        if not self.skills_root.exists():
            return

        for skill_dir in sorted(self.skills_root.iterdir()):
            if not skill_dir.is_dir():
                continue

            skill_name = skill_dir.name
            skill_md_path = skill_dir / "SKILL.md"
            if not skill_md_path.exists():
                continue

            frontmatter, _ = parse_frontmatter(
                skill_md_path.read_text(encoding="utf-8")
            )
            kind = self._detect_kind(skill_dir, skill_name)

            capability: CapabilityInfo | None = None
            manifest_path = skill_dir / "bmad-manifest.json"
            if manifest_path.exists():
                raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                module_code = raw.get("module-code", "")
                for cap in raw.get("capabilities", []):
                    capability = CapabilityInfo(
                        skill_name=skill_name,
                        module_code=module_code,
                        capability_name=cap["name"],
                        menu_code=cap.get("menu-code"),
                        phase=cap.get("phase-name"),
                        after=cap.get("after", []),
                        before=cap.get("before", []),
                        is_required=cap.get("is-required", False),
                        supports_headless=cap.get("supports-headless", False),
                        output_location=cap.get("output-location"),
                    )
                    self._cap_name_to_skill[cap["name"]] = skill_name
                    break  # one capability per skill in practice

            # Collect steps from steps-c/ (canonical) or steps/ (alternate layout)
            _steps_dir = (
                skill_dir / "steps-c" if (skill_dir / "steps-c").exists()
                else skill_dir / "steps" if (skill_dir / "steps").exists()
                else None
            )
            steps = sorted(
                p.name for p in _steps_dir.glob("step-*.md")
            ) if _steps_dir is not None else []

            prompts = sorted(
                p.name for p in (skill_dir / "prompts").glob("*.md")
            ) if (skill_dir / "prompts").exists() else []

            sub_agents = sorted(
                p.name for p in (skill_dir / "agents").glob("*.md")
            ) if (skill_dir / "agents").exists() else []

            self._skills[skill_name] = SkillInfo(
                name=skill_name,
                kind=kind,
                description=frontmatter.get("description", ""),
                root=skill_dir,
                capability=capability,
                steps=steps,
                prompts=prompts,
                sub_agents=sub_agents,
            )

        self._build_dependency_graph()

    # ------------------------------------------------------------------
    # Kind detection
    # ------------------------------------------------------------------

    @staticmethod
    def _detect_kind(skill_dir: Path, skill_name: str) -> str:
        if skill_name.startswith("bmad-agent-"):
            return "agent"
        # Both steps-c/ (canonical) and steps/ (alternate, e.g. bmad-create-architecture)
        if (skill_dir / "steps-c").exists() or (skill_dir / "steps").exists():
            return "step_workflow"
        if (skill_dir / "prompts").exists():
            return "stage_workflow"
        return "task"

    # ------------------------------------------------------------------
    # Dependency graph
    # ------------------------------------------------------------------

    def _build_dependency_graph(self) -> None:
        for skill_name, info in self._skills.items():
            self._dependencies[skill_name] = []
            self._dependents.setdefault(skill_name, [])

        for skill_name, info in self._skills.items():
            if info.capability is None:
                continue
            for cap_name in info.capability.after:
                dep_skill = self._resolve_cap_to_skill(cap_name)
                if dep_skill:
                    self._dependencies[skill_name].append(dep_skill)
                    self._dependents.setdefault(dep_skill, []).append(skill_name)

    def _resolve_cap_to_skill(self, cap_name: str) -> str | None:
        """Map a capability short-name (e.g. 'create-prd') to a skill name."""
        if cap_name in self._cap_name_to_skill:
            return self._cap_name_to_skill[cap_name]
        # Heuristic: 'create-prd' → 'bmad-create-prd'
        candidate = f"bmad-{cap_name}"
        if candidate in self._skills:
            return candidate
        return None

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_skill(self, skill_name: str) -> SkillInfo | None:
        return self._skills.get(skill_name)

    def list_all(self) -> list[SkillInfo]:
        return sorted(self._skills.values(), key=lambda s: s.name)

    def list_skills_by_kind(self, kind: str) -> list[SkillInfo]:
        return [s for s in self.list_all() if s.kind == kind]

    def list_skills_by_phase(self, phase: str) -> list[SkillInfo]:
        return [
            s for s in self.list_all()
            if s.capability and s.capability.phase == phase
        ]

    def get_dependencies(self, skill_name: str) -> list[str]:
        """Skill names that must run BEFORE skill_name."""
        return self._dependencies.get(skill_name, [])

    def get_dependents(self, skill_name: str) -> list[str]:
        """Skill names that depend on skill_name."""
        return self._dependents.get(skill_name, [])

    def resolve_menu_code(self, agent_skill: str, code: str) -> str | None:
        """Map an agent menu code (e.g. 'CB') to a target skill name.

        Reads the agent's base customize.toml directly (no merge — Phase 3
        adds the full resolver). Returns the 'skill' field of the matching
        menu entry, or None if not found.
        """
        import tomllib

        toml_path = self.skills_root / agent_skill / "customize.toml"
        if not toml_path.exists():
            return None
        with toml_path.open("rb") as fh:
            data = tomllib.load(fh)
        menu = data.get("agent", {}).get("menu", [])
        for entry in menu:
            if entry.get("code") == code:
                return entry.get("skill")
        return None

    def __len__(self) -> int:
        return len(self._skills)
