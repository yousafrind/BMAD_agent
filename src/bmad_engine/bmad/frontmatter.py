"""YAML frontmatter parser for SKILL.md and other BMAD content files.

BMAD uses standard Jekyll-style frontmatter: a YAML block delimited by
triple-dashes at the very top of the file.

    ---
    name: bmad-agent-analyst
    description: Strategic business analyst...
    ---

    # Body content starts here
"""
from __future__ import annotations

import yaml


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse YAML frontmatter from *text*.

    Returns (frontmatter_dict, body_text). If no frontmatter block is found,
    returns ({}, text) unchanged.
    """
    if not text.startswith("---"):
        return {}, text

    # Find the closing ---
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text

    yaml_block = text[3:end].strip()
    body = text[end + 4:].lstrip("\n")

    try:
        data = yaml.safe_load(yaml_block) or {}
    except yaml.YAMLError:
        data = {}

    return data, body
