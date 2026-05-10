"""LLM response parser + stage table parser — deterministic matching first.

Priority order (from spec):
  1. Halt markers (STOP and WAIT, halt and wait, etc.)
  2. Bracketed menu patterns [CODE] description
  3. Completion markers (WORKFLOW COMPLETE, SKILL COMPLETE, FINALIZE)
  4. Multi-instance artifact blocks (Phase 9)
  5. Default: document_section or chat
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, NamedTuple


@dataclass
class ParsedOutput:
    kind: Literal[
        "document_section",
        "user_input_required",
        "menu",
        "confirm_required",
        "skill_complete",
        "advance_stage",
        "fan_out_subagents",
        "dispatch",
        "chat",
        "epic_definition",
        "story_definition",
        "tech_spec_definition",
        "review_finding",
    ]
    content: str | None = None
    question: str | None = None
    menu: list[dict] | None = None
    has_menu: bool = False
    target_skill: str | None = None
    next_stage_id: str | None = None
    subagents: list[str] | None = None
    artifact: dict | None = None
    finding: dict | None = None
    summary: str | None = None
    section: str | None = None


# ---------------------------------------------------------------------------
# Halt detection
# ---------------------------------------------------------------------------

_HALT_PHRASES = [
    "stop and wait for user input",
    "halt and wait",
    "wait for user input",
    "wait for input",
]


def _extract_question_above_marker(response: str, marker: str) -> str:
    idx = response.lower().find(marker.lower())
    if idx == -1:
        return ""
    above = response[:idx].strip()
    lines = [ln.strip() for ln in above.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


# ---------------------------------------------------------------------------
# Menu detection
# ---------------------------------------------------------------------------

# Matches lines like:
#   [A] Description
#   **[A]** Description          (LLM sometimes bolds the code)
#   - [A] Description            (bullet list item)
#   - **[A]** Description        (bullet + bold)
#   * **[BP]** Description
_BRACKET_MENU_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?\*{0,2}\[([A-Z][A-Z0-9]*)\]\*{0,2}\s+(.+)",
    re.MULTILINE,
)

# Matches lines like:  1. Description (CODE)  or  1. Description
_NUMBERED_MENU_RE = re.compile(
    r"^\s*\d+\.\s+([^(\n]+?)(?:\s+\(([A-Z][A-Z0-9]*)\))?\s*$", re.MULTILINE
)


def parse_menu_from_response(response: str) -> list[dict] | None:
    """Extract a structured menu from *response*, or None if no menu found.

    Prefers bracketed [CODE] format; falls back to numbered list when ≥3
    items exist and they look like options.
    """
    bracket_matches = _BRACKET_MENU_RE.findall(response)
    if len(bracket_matches) >= 2:
        return [
            {"code": code.strip(), "description": desc.strip()}
            for code, desc in bracket_matches
        ]

    # Numbered list fallback — only if at least 3 items (avoids false positives)
    numbered_matches = _NUMBERED_MENU_RE.findall(response)
    if len(numbered_matches) >= 3:
        items = []
        for i, (desc, code) in enumerate(numbered_matches, start=1):
            entry: dict = {"description": desc.strip()}
            entry["code"] = code.strip() if code else str(i)
            items.append(entry)
        return items

    return None


# ---------------------------------------------------------------------------
# Completion markers
# ---------------------------------------------------------------------------

_COMPLETION_MARKERS = ["WORKFLOW COMPLETE", "SKILL COMPLETE", "FINALIZE"]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def parse_skill_output(response: str, expected: list[str]) -> ParsedOutput:
    """Parse an LLM response into a structured ParsedOutput.

    Detection order follows spec priority.
    """
    response_lower = response.lower()

    # 1. Halt detection
    for phrase in _HALT_PHRASES:
        if phrase in response_lower:
            question = _extract_question_above_marker(response, phrase)
            return ParsedOutput(kind="user_input_required", question=question or response)

    # 2. Menu detection
    menu = parse_menu_from_response(response)
    if menu:
        return ParsedOutput(kind="menu", menu=menu, has_menu=True, content=response)

    # 3. Completion markers
    for marker in _COMPLETION_MARKERS:
        if marker in response:
            return ParsedOutput(kind="skill_complete", content=response)

    # 4. Sub-agent fan-out detection (stage-based workflows)
    if "fan_out_subagents" in expected:
        subagents = _extract_sub_agent_list(response)
        if subagents:
            return ParsedOutput(kind="fan_out_subagents", subagents=subagents)

    # 5. Multi-instance (stub — fleshed out in Phase 9)

    # 6. Default
    if "document_section" in expected:
        return ParsedOutput(kind="document_section", content=response)
    return ParsedOutput(kind="chat", content=response)


# ---------------------------------------------------------------------------
# Step-based workflow output parser
# ---------------------------------------------------------------------------

# Minimum chars of substantive content before a menu to treat response as
# document_section-with-trailing-menu rather than a pure menu response.
_STEP_MENU_CONTENT_THRESHOLD = 150


def parse_step_output(response: str) -> ParsedOutput:
    """Parse an LLM response produced by a step-based workflow step.

    Key difference from parse_skill_output: when the response contains
    substantial content (>= threshold) before the first menu item, the
    output is classified as ``document_section`` with ``has_menu=True``
    and ``content`` set to the text preceding the menu.  This lets the
    handler accumulate the document section AND present the menu.
    """
    response_lower = response.lower()

    # 1. Halt detection — highest priority
    for phrase in _HALT_PHRASES:
        if phrase in response_lower:
            question = _extract_question_above_marker(response, phrase)
            return ParsedOutput(kind="user_input_required", question=question or response)

    # 2. Completion markers
    for marker in _COMPLETION_MARKERS:
        if marker in response:
            return ParsedOutput(kind="skill_complete", content=response)

    # 3. Menu detection — distinguish pure menu vs. document with trailing menu
    menu = parse_menu_from_response(response)
    if menu:
        # Locate the start of the first menu item in the raw response
        first_bracket = _BRACKET_MENU_RE.search(response)
        menu_start_idx = first_bracket.start() if first_bracket else len(response)

        content_before = response[:menu_start_idx].strip()
        if len(content_before) >= _STEP_MENU_CONTENT_THRESHOLD:
            return ParsedOutput(
                kind="document_section",
                content=content_before,
                menu=menu,
                has_menu=True,
            )
        return ParsedOutput(kind="menu", menu=menu, has_menu=True, content=response)

    # 4. Default: document section
    return ParsedOutput(kind="document_section", content=response)


# ---------------------------------------------------------------------------
# Validation finding parser
# ---------------------------------------------------------------------------

# Patterns that introduce a finding block.
# Group 1 = severity, Group 2 = title  (one or the other may be empty)
_FINDING_RE = re.compile(
    r"(?:"
    r"##\s+Finding\s*\d*[:\s]+\[?(HIGH|MEDIUM|LOW|INFO)\]?\s*[:\-]?\s*(.+)"  # ## Finding [HIGH]: title
    r"|"
    r"\*\*\[?(HIGH|MEDIUM|LOW|INFO)\]?\s*[:\-]?\s*(.+?)\*\*"                  # **[HIGH] title**
    r"|"
    r"\[?(HIGH|MEDIUM|LOW|INFO)\]\s+(.+)"                                       # [HIGH] title
    r")",
    re.IGNORECASE | re.MULTILINE,
)

_VALID_SEVERITIES = frozenset({"high", "medium", "low", "info"})


def parse_findings_from_response(response: str) -> list[dict]:
    """Extract structured finding records from a validation LLM response.

    Returns a list of dicts:
        [{severity, title, description}, ...]

    If no structured findings are detected, returns a single generic finding
    with severity="info" and the full response as description.
    """
    findings: list[dict] = []
    lines = response.splitlines()

    for i, line in enumerate(lines):
        m = _FINDING_RE.search(line)
        if not m:
            continue

        # Pull severity and title from whichever capturing group matched
        severity = (m.group(1) or m.group(3) or m.group(5) or "info").lower()
        title = (m.group(2) or m.group(4) or m.group(6) or "").strip()

        if severity not in _VALID_SEVERITIES or not title:
            continue

        # Collect the description lines that follow (until next finding or blank section)
        desc_lines: list[str] = []
        for j in range(i + 1, min(i + 10, len(lines))):
            follow = lines[j].strip()
            if not follow:
                break
            if _FINDING_RE.search(follow):
                break
            desc_lines.append(follow)

        findings.append({
            "severity": severity,
            "title": title,
            "description": " ".join(desc_lines),
        })

    if not findings:
        findings.append({
            "severity": "info",
            "title": "Validation review",
            "description": response[:500],
        })

    return findings


# ---------------------------------------------------------------------------
# Sub-agent fan-out detection
# ---------------------------------------------------------------------------

_FANOUT_RE = re.compile(
    r"(?:invoke sub-?agents?|fan.?out sub-?agents?|delegating to)[:\s]+([^\n]+)",
    re.IGNORECASE,
)
_AGENT_SPLIT_RE = re.compile(r"[,;]+\s*|\s+and\s+")


def _extract_sub_agent_list(response: str) -> list[str] | None:
    """Extract sub-agent filenames from a fan-out directive in *response*."""
    m = _FANOUT_RE.search(response)
    if not m:
        return None
    raw = m.group(1).strip()
    parts = [p.strip().rstrip(".") for p in _AGENT_SPLIT_RE.split(raw) if p.strip()]
    # Normalise: ensure .md suffix
    agents = []
    for p in parts:
        if p:
            agents.append(p if p.endswith(".md") else f"{p}.md")
    return agents or None


# ---------------------------------------------------------------------------
# Stage table parsing (for stage-based workflows)
# ---------------------------------------------------------------------------


class StageInfo(NamedTuple):
    id: str           # prompt filename, e.g. "contextual-discovery.md" or "SKILL.md"
    name: str         # human label, e.g. "Stage 2: Contextual Discovery"
    prompt_file: str  # same as id


_TABLE_ROW_RE = re.compile(r"^\|(.+)\|$", re.MULTILINE)


def parse_stages_from_skill_md(
    skill_md_body: str,
    available_prompts: list[str],
) -> list[StageInfo]:
    """Extract ordered stage definitions from a stage-based SKILL.md.

    Looks for a markdown table whose rows contain .md filenames.  If none is
    found, falls back to [SKILL.md] + sorted(available_prompts).
    """
    rows = _TABLE_ROW_RE.findall(skill_md_body)
    stages: list[StageInfo] = []

    if rows and len(rows) >= 2:
        for row in rows:
            cells = [c.strip() for c in row.split("|") if c.strip()]
            if not cells or set(cells[0]) <= {"-", " "}:
                continue  # skip separator / header-separator rows
            # Find the cell that looks like a filename
            file_cell = None
            for cell in reversed(cells):
                cleaned = cell.strip().strip("`")
                # Accept bare filename or prompts/filename path
                if cleaned.endswith(".md"):
                    file_cell = cleaned
                    break
            if file_cell is None:
                continue
            # Normalise: strip leading "prompts/" prefix if present
            if file_cell.lower().startswith("prompts/"):
                file_cell = file_cell[len("prompts/"):]
            name = cells[0] if len(cells) > 1 else file_cell
            stages.append(StageInfo(id=file_cell, name=name, prompt_file=file_cell))

        if len(stages) >= 2:
            return stages

    # Fallback: SKILL.md is always stage 1, then sorted prompt files
    stages = [StageInfo(id="SKILL.md", name="Stage 1", prompt_file="SKILL.md")]
    for i, pf in enumerate(sorted(available_prompts), start=2):
        stages.append(StageInfo(id=pf, name=f"Stage {i}", prompt_file=pf))
    return stages


# ---------------------------------------------------------------------------
# Multi-instance artifact parsers (Phase 9)
# ---------------------------------------------------------------------------

_EPIC_HEADER_RE = re.compile(
    r"^#{1,3}\s+Epic\s*(?:\d+(?:\.\d+)*)?\s*(?:[:—–\-]+\s*)(.+?)$",
    re.IGNORECASE | re.MULTILINE,
)
_STORY_HEADER_RE = re.compile(
    r"^#{2,4}\s+(?:User\s+)?Story\s*(?:[\d.]+)?\s*(?:[:—–\-]+\s*)(.+?)$",
    re.IGNORECASE | re.MULTILINE,
)
_SLUG_RE = re.compile(r"^[\*_]*Slug[\*_:]*\s*[:\-]?\s*(.+)", re.IGNORECASE | re.MULTILINE)
_AC_ITEM_RE = re.compile(r"^[-*]\s+(?:\[[xX ]\]\s+)?(.+)$", re.MULTILINE)


def _slugify(title: str) -> str:
    s = title.lower().strip()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"\s+", "-", s)
    return s[:80].strip("-")


def _extract_acceptance_criteria(text: str) -> list[dict]:
    """Pull acceptance criteria bullet points from a text block."""
    lines = text.splitlines()
    in_ac = False
    items: list[dict] = []
    for line in lines:
        if re.search(r"acceptance\s+criteria", line, re.IGNORECASE):
            in_ac = True
            continue
        if in_ac:
            stripped = line.strip()
            if not stripped:
                continue
            m = _AC_ITEM_RE.match(stripped)
            if m:
                items.append({"text": m.group(1).strip()})
            elif stripped.startswith("#"):
                in_ac = False
    return items


def _split_on_headers(text: str, header_re: re.Pattern) -> list[tuple[str, str, int]]:
    """Split *text* on *header_re* matches.

    Returns [(title, body, start_pos), ...] ordered by appearance.
    """
    matches = list(header_re.finditer(text))
    if not matches:
        return []
    segments: list[tuple[str, str, int]] = []
    for i, m in enumerate(matches):
        title = m.group(1).strip()
        body_start = m.end()
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[body_start:body_end].strip()
        segments.append((title, body, m.start()))
    return segments


def parse_epics_and_stories_from_response(response: str) -> list[dict]:
    """Parse a create-epics-and-stories LLM response.

    Returns a list of epic dicts::

        [{
            "title": str,
            "slug":  str,
            "description": str,
            "stories": [
                {
                    "title": str,
                    "slug":  str,
                    "content": str,
                    "acceptance_criteria": [{"text": str}],
                }
            ]
        }]
    """
    epic_segments = _split_on_headers(response, _EPIC_HEADER_RE)
    if not epic_segments:
        # No explicit epic headers — treat whole response as a single unnamed epic
        epic_segments = [("Unnamed Epic", response, 0)]

    epics: list[dict] = []
    for epic_title, epic_body, _ in epic_segments:
        slug_m = _SLUG_RE.search(epic_body)
        epic_slug = slug_m.group(1).strip() if slug_m else _slugify(epic_title)

        story_segments = _split_on_headers(epic_body, _STORY_HEADER_RE)
        stories: list[dict] = []
        for s_title, s_body, _ in story_segments:
            s_slug_m = _SLUG_RE.search(s_body)
            s_slug = s_slug_m.group(1).strip() if s_slug_m else _slugify(s_title)
            ac = _extract_acceptance_criteria(s_body)
            stories.append({
                "title": s_title,
                "slug": s_slug,
                "content": s_body,
                "acceptance_criteria": ac,
            })

        # Description = epic body before first story header
        first_story = _STORY_HEADER_RE.search(epic_body)
        description = epic_body[: first_story.start()].strip() if first_story else epic_body[:400]

        epics.append({
            "title": epic_title,
            "slug": epic_slug,
            "description": description,
            "stories": stories,
        })

    return epics


def parse_single_story_from_response(response: str) -> dict:
    """Parse a single-story LLM response.

    Returns::

        {
            "title": str,
            "slug":  str,
            "content": str,
            "acceptance_criteria": [{"text": str}],
        }
    """
    # Try to extract title from first heading
    heading_m = re.search(r"^#{1,3}\s+(.+)$", response, re.MULTILINE)
    title = heading_m.group(1).strip() if heading_m else "Story"
    # Strip "Story: " prefix if present
    title = re.sub(r"^(?:User\s+)?Story\s*[:\-]\s*", "", title, flags=re.IGNORECASE)

    slug_m = _SLUG_RE.search(response)
    slug = slug_m.group(1).strip() if slug_m else _slugify(title)
    ac = _extract_acceptance_criteria(response)

    return {
        "title": title,
        "slug": slug,
        "content": response,
        "acceptance_criteria": ac,
    }


def parse_tech_spec_from_response(response: str) -> dict:
    """Parse a quick-dev / tech-spec LLM response.

    Returns::

        {
            "title": str,
            "slug":  str,
            "content": str,
        }
    """
    heading_m = re.search(r"^#{1,3}\s+(.+)$", response, re.MULTILINE)
    title = heading_m.group(1).strip() if heading_m else "Tech Spec"
    title = re.sub(r"^Tech\s+Spec[:\-\s]+", "", title, flags=re.IGNORECASE)

    slug_m = _SLUG_RE.search(response)
    slug = slug_m.group(1).strip() if slug_m else _slugify(title)

    return {"title": title, "slug": slug, "content": response}
