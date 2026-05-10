"""Prompt builders — construct message lists for LLM calls."""
from __future__ import annotations

from bmad_engine.bmad.variables import VariableContext


_AGENT_FRAMING = (
    "You are a specialized BMAD methodology assistant.\n"
    "Execute the agent persona, instructions, and menu described below exactly "
    "as specified. When presenting your menu to the user, use the [CODE] format "
    "for each option (e.g., [BP] Brainstorm Product)."
)


def build_agent_prompt(
    skill_md_body: str,
    initial_input: str | None,
    ctx: VariableContext,
    conversation_history: list[dict] | None = None,
) -> list[dict]:
    """Build the message list for an agent skill LLM call.

    Structure (per spec):
      [system] framing block
      [system] skill_md body (persona + activation + menu)
      [user]   initial_input  (optional)
      [...]    conversation_history (optional, for resume)
    """
    messages: list[dict] = [
        {"role": "system", "content": _AGENT_FRAMING},
        {"role": "system", "content": skill_md_body},
    ]
    if conversation_history:
        messages.extend(conversation_history)
    if initial_input:
        messages.append({"role": "user", "content": initial_input})
    return messages


_STEP_FRAMING = """\
You are a BMAD methodology expert running inside a headless engine.
Your output has exactly TWO channels:

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHANNEL 1 — CONVERSATION  (goes to the terminal, the user reads this)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Everything you write normally is conversation: greetings, questions,
analysis, menus, status updates. This text is shown to the user live.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CHANNEL 2 — DOCUMENT  (written to the PRD file, the user reads this later)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
When you are ready to write content into the PRD output file, wrap it in:

  <document_section>
  ... markdown content to append to the PRD file ...
  </document_section>

ONLY the content inside <document_section> tags is written to prd.md.
Everything outside those tags is conversation only and never touches the file.
You may include multiple <document_section> blocks in one response if a step
produces several distinct sections.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OPERATING CONSTRAINTS — NO EXCEPTIONS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
YOU HAVE NO TOOLS. NO BASH. NO FILE SYSTEM. NO SCRIPTS.
The engine has already handled all file I/O before this call.

NEVER output:
  • <bash>...</bash>, <tool_calls>, <invoke>, <function_calls> blocks
  • python3 / shell command lines
  • Narration of file reads, script runs, or tool invocations ("Let me read…",
    "Running…", "Executing…", "I'll check…")
  • Any pretense that you executed code or got a result from it

The engine has already:
  ✓ Resolved workflow customization (customize.toml merged)
  ✓ Loaded project config (user_name, communication_language, etc.)
  ✓ Loaded the PRD template into the database
  ✓ Loaded upstream documents (product brief shown below if available)
  ✓ Resolved all {variable} tokens in this prompt

If a step says "read file X" → the content is already in your context.
If it says "run script Y" → skip it, result is pre-loaded.
If it says "copy template" → template is already initialised.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULES FOR MENUS AND HALTING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  • Output menus in [CODE] Description format (e.g. [C] Continue)
  • After presenting a menu or question, STOP — do not advance yourself
  • The engine reads the user's reply and calls you again with the next step
"""


def build_step_prompt(
    skill_md_body: str,
    step_content: str,
    ctx: VariableContext,
    conversation_history: list[dict] | None = None,
    upstream_context: str | None = None,
) -> list[dict]:
    """Build the prompt for a single step in a step-based workflow.

    Just-in-time: only the current step is included, never future steps.
    upstream_context is injected before the step so the LLM knows what
    product/brief it is working from.
    """
    messages: list[dict] = [
        {"role": "system", "content": _STEP_FRAMING},
        {"role": "system", "content": skill_md_body},
    ]
    if upstream_context:
        messages.append({
            "role": "system",
            "content": (
                "## Upstream Context — Planning Documents\n\n"
                "The following planning documents have already been completed and approved. "
                "They are the single source of truth. Do NOT ask the user to provide or "
                "locate these files — they are pre-loaded here. Use them directly.\n\n"
                + upstream_context
            ),
        })
    messages.append({"role": "system", "content": f"## Current Step\n\n{step_content}"})
    if conversation_history:
        messages.extend(conversation_history)
    return messages


_STAGE_FRAMING = """\
You are a BMAD methodology expert operating in DOCUMENT GENERATION MODE.

YOU HAVE NO TOOLS. NO BASH. NO FILE SYSTEM. NO SCRIPTS.
The engine has pre-loaded all files and context before this call.

FORBIDDEN — never output:
  • <bash>...</bash> or any bash/shell code blocks
  • <tool_calls>, <invoke>, <function_calls> blocks
  • Narration of file reads, script executions, or tool invocations
  • Meta-commentary about what you "are about to do"

YOUR JOB: Follow the stage instructions. Generate actual document content.
Ask the user questions when required. Output menus in [CODE] format.
Halt after presenting a menu or question — do not proceed automatically.
"""


def build_stage_prompt(
    skill_md_body: str,
    stage_content: str,
    ctx: VariableContext,
    conversation_history: list[dict] | None = None,
    sub_agent_outputs: list[str] | None = None,
    upstream_context: str | None = None,
) -> list[dict]:
    """Build the prompt for a single stage in a stage-based workflow."""
    messages: list[dict] = [
        {"role": "system", "content": _STAGE_FRAMING},
        {"role": "system", "content": skill_md_body},
    ]
    if upstream_context:
        messages.append({
            "role": "system",
            "content": (
                "## Pre-Loaded Project Context\n\n"
                "The following project artifacts have been pre-loaded by the engine. "
                "They are the single source of truth. Do NOT ask the user to paste or "
                "locate any files — everything is already here. Use it directly.\n\n"
                + upstream_context
            ),
        })
    messages.append({"role": "system", "content": f"## Current Stage\n\n{stage_content}"})
    if sub_agent_outputs:
        combined = "\n\n---\n\n".join(sub_agent_outputs)
        messages.append({
            "role": "system",
            "content": f"## Sub-Agent Outputs\n\n{combined}",
        })
    if conversation_history:
        messages.extend(conversation_history)
    return messages
