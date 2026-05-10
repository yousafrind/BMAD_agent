"""Variable context and {var} substitution for BMAD skill content."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class VariableContext:
    """Snapshot of all variables available for substitution."""

    # Skill-local
    skill_root: str = ""
    skill_name: str = ""

    # Project-level
    project_root: str = ""
    project_name: str = ""

    # From _bmad/bmm/config.yaml
    user_name: str = "user"
    user_skill_level: str = "intermediate"
    communication_language: str = "English"
    document_output_language: str = "English"
    output_folder: str = ""
    planning_artifacts: str = ""
    implementation_artifacts: str = ""
    project_knowledge: str = ""

    # From resolved customization block
    customization: dict[str, Any] = field(default_factory=dict)

    # Computed
    date: str = field(default_factory=lambda: date.today().isoformat())


def _build_flat_map(ctx: VariableContext) -> dict[str, str]:
    """Return every substitution key → value pair, including dotted paths."""
    m: dict[str, str] = {
        "project-root": ctx.project_root,
        "skill-root": ctx.skill_root,
        "skill-name": ctx.skill_name,
        "project_name": ctx.project_name,
        "user_name": ctx.user_name,
        "user_skill_level": ctx.user_skill_level,
        "communication_language": ctx.communication_language,
        "document_output_language": ctx.document_output_language,
        "output_folder": ctx.output_folder,
        "planning_artifacts": ctx.planning_artifacts,
        "implementation_artifacts": ctx.implementation_artifacts,
        "project_knowledge": ctx.project_knowledge,
        "date": ctx.date,
    }

    # Flatten customization under both "agent.*" and "workflow.*" namespaces,
    # plus the raw key for convenience (e.g. {icon} works if unambiguous).
    for ns in ("agent", "workflow"):
        for k, v in ctx.customization.items():
            if k == "menu":
                m[f"{ns}.menu"] = _format_menu(v) if isinstance(v, list) else str(v)
            elif isinstance(v, (str, int, float, bool)):
                m[f"{ns}.{k}"] = str(v)
                m.setdefault(k, str(v))

    return m


def _format_menu(menu: list[dict]) -> str:
    lines = []
    for entry in menu:
        code = entry.get("code", "?")
        desc = entry.get("description", "")
        lines.append(f"[{code}] {desc}")
    return "\n".join(lines)


_VAR_RE = re.compile(r"\{([^{}]+)\}")


def substitute_vars(content: str, ctx: VariableContext) -> str:
    """Replace all {variable} patterns in *content* with values from *ctx*.

    Unresolved variables are left as-is (not stripped or errored).
    """
    flat = _build_flat_map(ctx)

    def replacer(m: re.Match) -> str:
        key = m.group(1)
        return flat.get(key, m.group(0))

    return _VAR_RE.sub(replacer, content)
