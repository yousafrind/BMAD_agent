"""Tests for LlmClient (mock-based, no real API calls)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bmad_engine.llm.client import LlmClient
from bmad_engine.llm.router import MODEL_CHAT, MODEL_REASONER


def _make_chunk(content: str | None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    return chunk


async def _fake_stream(chunks):
    for c in chunks:
        yield c


@pytest.fixture
def mock_openai(monkeypatch):
    """Patch AsyncOpenAI so no real HTTP calls are made."""
    mock_client = MagicMock()
    mock_client.close = AsyncMock()
    mock_client.chat = MagicMock()
    mock_client.chat.completions = MagicMock()

    with patch("bmad_engine.llm.client.AsyncOpenAI", return_value=mock_client):
        yield mock_client


@pytest.fixture
def llm(mock_openai):
    return LlmClient(api_key="test-key", base_url="https://api.deepseek.com")


def _setup_stream(mock_openai, chunks):
    """Wire mock_openai to return chunks as an async iterator."""
    mock_stream = _fake_stream(chunks)
    mock_openai.chat.completions.create = AsyncMock(return_value=mock_stream)
    return mock_stream


@pytest.mark.asyncio
async def test_stream_yields_tokens(llm, mock_openai):
    _setup_stream(mock_openai, [
        _make_chunk("Hello"),
        _make_chunk(", "),
        _make_chunk("world"),
    ])
    tokens = [t async for t in llm.stream([{"role": "user", "content": "hi"}])]
    assert tokens == ["Hello", ", ", "world"]


@pytest.mark.asyncio
async def test_stream_skips_none_content(llm, mock_openai):
    _setup_stream(mock_openai, [
        _make_chunk(None),
        _make_chunk("hi"),
        _make_chunk(""),
    ])
    tokens = [t async for t in llm.stream([{"role": "user", "content": "x"}])]
    assert tokens == ["hi"]


@pytest.mark.asyncio
async def test_stream_skips_empty_choices(llm, mock_openai):
    chunk_no_choices = MagicMock()
    chunk_no_choices.choices = []
    _setup_stream(mock_openai, [chunk_no_choices, _make_chunk("ok")])
    tokens = [t async for t in llm.stream([{"role": "user", "content": "x"}])]
    assert tokens == ["ok"]


@pytest.mark.asyncio
async def test_complete_joins_tokens(llm, mock_openai):
    _setup_stream(mock_openai, [_make_chunk("foo"), _make_chunk("bar")])
    result = await llm.complete([{"role": "user", "content": "x"}])
    assert result == "foobar"


@pytest.mark.asyncio
async def test_stream_uses_agent_id_for_routing(llm, mock_openai):
    _setup_stream(mock_openai, [_make_chunk("x")])
    _ = [t async for t in llm.stream(
        [{"role": "user", "content": "x"}],
        agent_id="bmad-agent-pm",
    )]
    call_kwargs = mock_openai.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == MODEL_REASONER


@pytest.mark.asyncio
async def test_stream_uses_explicit_model(llm, mock_openai):
    _setup_stream(mock_openai, [_make_chunk("x")])
    _ = [t async for t in llm.stream(
        [{"role": "user", "content": "x"}],
        agent_id="bmad-agent-pm",   # would be reasoner
        model="deepseek-chat",       # explicit override
    )]
    call_kwargs = mock_openai.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "deepseek-chat"


@pytest.mark.asyncio
async def test_close_calls_inner_client(llm, mock_openai):
    await llm.close()
    mock_openai.close.assert_called_once()
