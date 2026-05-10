"""OpenAI-compatible LLM client for the BMAD engine."""
from __future__ import annotations

from typing import AsyncIterator

from openai import AsyncOpenAI

from bmad_engine.llm.router import resolve_model
from bmad_engine.llm.streaming import iter_stream_tokens

_DEFAULT_BASE_URL = "https://api.deepseek.com"
_DEFAULT_TEMPERATURE = 0.7


class LlmClient:
    """Thin async wrapper around the OpenAI-compatible streaming API.

    Usage::

        client = LlmClient(api_key="sk-...", base_url="https://api.deepseek.com")

        async for token in client.stream(messages, agent_id="bmad-agent-pm"):
            print(token, end="", flush=True)
    """

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = _DEFAULT_BASE_URL,
        default_model: str = "deepseek-chat",
    ) -> None:
        if not api_key:
            raise ValueError(
                "No LLM API key provided. Set DEEPSEEK_API_KEY in your environment "
                "or in a .env file in the directory where you run bmad-engine. "
                "See .env.example for the expected format."
            )
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
        )
        self._default_model = default_model

    # ------------------------------------------------------------------
    # Streaming interface
    # ------------------------------------------------------------------

    async def stream(
        self,
        messages: list[dict],
        *,
        agent_id: str | None = None,
        skill_kind: str | None = None,
        model: str | None = None,
        temperature: float = _DEFAULT_TEMPERATURE,
    ) -> AsyncIterator[str]:
        """Stream text tokens for *messages*.

        Model selection priority:
          1. Explicit *model* argument
          2. Resolved from *agent_id* via router
          3. *self._default_model*
        """
        resolved = model or (
            resolve_model(agent_id, skill_kind) if agent_id else self._default_model
        )
        response = await self._client.chat.completions.create(
            model=resolved,
            messages=messages,
            stream=True,
            temperature=temperature,
        )
        async for token in iter_stream_tokens(response):
            yield token

    # ------------------------------------------------------------------
    # Non-streaming convenience
    # ------------------------------------------------------------------

    async def complete(
        self,
        messages: list[dict],
        *,
        agent_id: str | None = None,
        skill_kind: str | None = None,
        model: str | None = None,
        temperature: float = _DEFAULT_TEMPERATURE,
    ) -> str:
        """Collect full streamed response as a single string."""
        tokens: list[str] = []
        async for token in self.stream(
            messages,
            agent_id=agent_id,
            skill_kind=skill_kind,
            model=model,
            temperature=temperature,
        ):
            tokens.append(token)
        return "".join(tokens)

    # ------------------------------------------------------------------
    # Resource management
    # ------------------------------------------------------------------

    async def close(self) -> None:
        await self._client.close()
