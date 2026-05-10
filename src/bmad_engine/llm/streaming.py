"""Async token iterator extracted from an OpenAI-compatible stream response."""
from __future__ import annotations

from typing import AsyncIterator, Any


async def iter_stream_tokens(stream: Any) -> AsyncIterator[str]:
    """Yield text content tokens from an openai AsyncStream[ChatCompletionChunk].

    Skips empty deltas and reasoning_content (deepseek-reasoner chain-of-thought).
    Only the final assistant content reaches the caller.
    """
    async for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        content: str | None = getattr(delta, "content", None)
        if content:
            yield content
