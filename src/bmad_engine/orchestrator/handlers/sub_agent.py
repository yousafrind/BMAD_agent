"""Sub-agent runner — executes a workflow's own agents/*.md persona."""
from __future__ import annotations

import asyncio
from pathlib import Path

from bmad_engine.bmad.skills import SkillLoader
from bmad_engine.bmad.variables import VariableContext, substitute_vars
from bmad_engine.llm.client import LlmClient


_SUB_AGENT_FRAMING = (
    "You are a specialized sub-agent assisting a BMAD methodology workflow.\n"
    "Your role is described below. Produce your analysis or output based on "
    "the context provided. Be thorough and direct."
)


async def run_sub_agent(
    parent_skill_name: str,
    agent_filename: str,
    context: str,
    files: SkillLoader,
    llm: LlmClient,
    ctx: VariableContext,
) -> str:
    """Run a single sub-agent and return its output string.

    Sub-agent output is captured internally — it never streams to the UI.
    """
    persona = files.sub_agent(parent_skill_name, agent_filename)
    persona = substitute_vars(persona, ctx)

    messages = [
        {"role": "system", "content": _SUB_AGENT_FRAMING},
        {"role": "system", "content": persona},
        {"role": "user", "content": context},
    ]
    return await llm.complete(messages, agent_id=parent_skill_name, skill_kind="sub_agent")


async def run_sub_agents_parallel(
    parent_skill_name: str,
    agent_filenames: list[str],
    context: str,
    files: SkillLoader,
    llm: LlmClient,
    ctx: VariableContext,
) -> list[tuple[str, str]]:
    """Run all sub-agents concurrently; return [(filename, output), ...]."""
    tasks = [
        run_sub_agent(parent_skill_name, fn, context, files, llm, ctx)
        for fn in agent_filenames
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    outputs: list[tuple[str, str]] = []
    for fn, result in zip(agent_filenames, results):
        if isinstance(result, Exception):
            outputs.append((fn, f"[Sub-agent {fn} failed: {result}]"))
        else:
            outputs.append((fn, result))
    return outputs
