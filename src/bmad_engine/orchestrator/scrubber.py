"""Scrubber — strip BMAD-internal and Claude-Code-specific content from LLM output.

The SKILL.md files were written for Claude Code, which can execute bash and
use tool calls.  When the same prompts are sent to a plain LLM it sometimes
emits <bash>...</bash>, <tool_calls>...</tool_calls>, or similar blocks in
its response.  This module strips those before the content is saved as an
artifact or shown to the user.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Block patterns — matched greedily with DOTALL, removed entirely
# ---------------------------------------------------------------------------

_BLOCK_PATTERNS: list[re.Pattern] = [
    # <bash>...</bash>
    re.compile(r"<bash>.*?</bash>", re.DOTALL | re.IGNORECASE),
    # <tool_calls>...</tool_calls>
    re.compile(r"<tool_calls>.*?</tool_calls>", re.DOTALL | re.IGNORECASE),
    # <invoke name="...">...</invoke>
    re.compile(r"<invoke\b[^>]*>.*?</invoke>", re.DOTALL | re.IGNORECASE),
    # <function_calls>...</function_calls>
    re.compile(r"<function_calls>.*?</function_calls>", re.DOTALL | re.IGNORECASE),
    # ```bash ... ``` fenced code blocks that look like shell commands
    re.compile(r"```bash\n.*?```", re.DOTALL),
    # ```shell ... ```
    re.compile(r"```shell\n.*?```", re.DOTALL),
]

# ---------------------------------------------------------------------------
# Line patterns — lines matching these are dropped
# ---------------------------------------------------------------------------

_LINE_PATTERNS: list[re.Pattern] = [
    # Stray opening/closing tags on their own line
    re.compile(r"^\s*</?bash\s*>\s*$", re.IGNORECASE),
    re.compile(r"^\s*</?tool_calls\s*>\s*$", re.IGNORECASE),
    re.compile(r"^\s*</?invoke\b[^>]*>\s*$", re.IGNORECASE),
    re.compile(r"^\s*</?function_calls\s*>\s*$", re.IGNORECASE),
    # Lines that are just "python3 <path>" invocations
    re.compile(r"^\s*python3?\s+[\"']?[A-Za-z/\\].+\.py", re.IGNORECASE),
]


_DOC_SECTION_RE = re.compile(
    r"<document_section>(.*?)</document_section>",
    re.DOTALL | re.IGNORECASE,
)


def extract_document_sections(text: str) -> tuple[str, str]:
    """Split an LLM response into (document_content, conversation_text).

    document_content  — joined text from all <document_section> blocks.
                        This is what gets appended to the artifact file.
    conversation_text — text with <document_section> tags stripped out.
                        This is what the terminal shows and what goes into
                        conversation history for the next LLM call.

    If no <document_section> tags are present, document_content is empty
    and conversation_text is the full response.
    """
    doc_parts = _DOC_SECTION_RE.findall(text)
    document_content = "\n\n".join(part.strip() for part in doc_parts if part.strip())
    # Strip the tags (and their content) from the conversation text so the
    # user's terminal doesn't show a raw <document_section> dump.
    conversation_text = _DOC_SECTION_RE.sub("", text).strip()
    return document_content, conversation_text


def scrub(text: str) -> str:
    """Remove tool-call and bash blocks from *text*, collapse excess blank lines.

    Call this on every LLM response before saving to DB or writing to disk.
    """
    # First pass: remove block patterns
    for pattern in _BLOCK_PATTERNS:
        text = pattern.sub("", text)

    # Second pass: filter lines
    lines = text.splitlines()
    kept: list[str] = []
    for line in lines:
        if any(p.match(line) for p in _LINE_PATTERNS):
            continue
        kept.append(line)

    # Collapse runs of more than 2 consecutive blank lines
    result_lines: list[str] = []
    blank_run = 0
    for line in kept:
        if line.strip() == "":
            blank_run += 1
            if blank_run <= 2:
                result_lines.append(line)
        else:
            blank_run = 0
            result_lines.append(line)

    return "\n".join(result_lines).strip()
