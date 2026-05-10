"""Uniform skill activation sequence (Steps 1-8 from spec).

Every skill — agent or workflow — runs this before its handler dispatches.
Returns a VariableContext the handler uses for prompt construction and
variable substitution.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from bmad_engine.bmad.config import BmadConfig
from bmad_engine.bmad.customization import CustomizationResolver
from bmad_engine.bmad.variables import VariableContext


@dataclass
class ActivationResult:
    ctx: VariableContext
    customization: dict
    persistent_facts: list[str] = field(default_factory=list)


def activate_skill(
    skill_name: str,
    skill_kind: str,
    skills_root: Path,
    meta_root: Path,
    project_row,
) -> ActivationResult:
    """Run the uniform activation sequence for *skill_name*.

    Steps executed:
      1. Resolve customization block (three-tier TOML merge)
      2. (prepend steps are no-ops in our model)
      3. Persona / workflow context handled by handler's prompt builder
      4. Load persistent facts (file: entries resolved against project_root)
      5. Load config.yaml (supplies variable values)
      6-7. Greet + append steps → handler-specific
      8. Build and return VariableContext
    """
    block_key = "agent" if skill_kind == "agent" else "workflow"
    resolver = CustomizationResolver(skills_root, meta_root)
    customization = resolver.resolve(skill_name, key=block_key)

    config = BmadConfig.load(meta_root)

    # project_root is two levels up from .claude/skills/
    project_root = skills_root.parent.parent

    persistent_facts: list[str] = []
    for entry in customization.get("persistent_facts", []):
        if entry.startswith("file:"):
            raw_path = entry[5:].strip()
            file_path = Path(raw_path)
            if not file_path.is_absolute():
                file_path = project_root / raw_path
            if file_path.exists():
                try:
                    persistent_facts.append(file_path.read_text(encoding="utf-8"))
                except OSError:
                    pass
        else:
            persistent_facts.append(entry)

    project_root_str = str(project_root)

    # Resolve filesystem path variables from config.yaml.
    #
    # The installer writes templates like:
    #   planning_artifacts: '{project-root}/{output_folder}/planning-artifacts'
    #
    # where {output_folder} is a *relative* path segment (e.g. "_bmad-output"),
    # NOT an absolute path.  We therefore derive two forms:
    #   output_folder_rel  — relative segment, used for substituting {output_folder}
    #                        inside templates that already contain {project-root}
    #   resolved_output_folder — full absolute path, stored in ctx.output_folder

    raw_output = config.output_folder  # may be "" or a template or a plain relative path

    if not raw_output:
        # Not written by the installer — use BMAD default relative name
        output_folder_rel = "_bmad-output"
    elif "{project-root}" in raw_output:
        # Template like "{project-root}/_bmad-output" — extract the relative part
        output_folder_rel = raw_output.replace("{project-root}", "").lstrip("/\\")
    else:
        # Already a relative or absolute path — use as-is
        output_folder_rel = raw_output

    resolved_output_folder = str(project_root / output_folder_rel)

    def _resolve_path_template(template: str, fallback: str) -> str:
        """Substitute {project-root} and {output_folder} in a path template."""
        if not template:
            return fallback
        result = template.replace("{project-root}", project_root_str)
        result = result.replace("{output_folder}", output_folder_rel)
        return result

    resolved_planning = _resolve_path_template(
        config.planning_artifacts,
        str(project_root / "_bmad-output" / "planning-artifacts"),
    )
    resolved_implementation = _resolve_path_template(
        config.implementation_artifacts,
        str(project_root / "_bmad-output" / "implementation-artifacts"),
    )

    ctx = VariableContext(
        skill_root=str(skills_root / skill_name),
        skill_name=skill_name,
        project_root=project_root_str,
        project_name=config.project_name or project_row.name,
        user_name=config.user_name or project_row.user_name,
        user_skill_level=config.user_skill_level or project_row.user_skill_level,
        communication_language=(
            config.communication_language or project_row.communication_language
        ),
        document_output_language=(
            config.document_output_language or project_row.document_output_language
        ),
        output_folder=resolved_output_folder,
        planning_artifacts=resolved_planning,
        implementation_artifacts=resolved_implementation,
        project_knowledge=config.project_knowledge or "",
        customization=customization,
    )

    return ActivationResult(ctx=ctx, customization=customization, persistent_facts=persistent_facts)
