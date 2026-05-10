"""Inline file-reference expander for BMAD step/stage content."""
from __future__ import annotations

import re
from pathlib import Path

from bmad_engine.bmad.skills import SkillLoader
from bmad_engine.bmad.variables import VariableContext

# Matches [[file:relative/path.md]] directives
_FILE_REF_RE = re.compile(r"\[\[file:([^\]]+)\]\]")


def resolve_references(
    content: str,
    skill_name: str,
    files: SkillLoader,
    ctx: VariableContext,
) -> str:
    """Expand [[file:path]] inline references in *content*.

    Resolution order per reference path:
      1. As a resource  (resources/<path>)
      2. As a data file (data/<path>)
      3. Directly under the skill root
    Unresolvable references are left verbatim.
    """

    def _expand(m: re.Match) -> str:
        ref = m.group(1).strip()
        # Strip any leading directory prefix the author may have included
        bare = re.sub(r"^(resources|data)/", "", ref)

        for loader, name in [(files.resource, bare), (files.data, bare)]:
            try:
                return loader(skill_name, name)
            except (FileNotFoundError, OSError):
                pass

        # Fallback: direct read relative to skill root
        candidate = Path(files.skills_root) / skill_name / ref
        if candidate.is_file():
            try:
                return candidate.read_text(encoding="utf-8")
            except OSError:
                pass

        return m.group(0)  # leave as-is if not found

    return _FILE_REF_RE.sub(_expand, content)
