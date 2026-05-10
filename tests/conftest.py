"""Shared pytest fixtures."""
from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from bmad_engine.db.models import Base
from bmad_engine.db.session import make_engine, make_session_factory


@pytest_asyncio.fixture
async def memory_engine() -> AsyncIterator[AsyncEngine]:
    """An in-memory async SQLite engine with the schema applied."""
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def memory_session(memory_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    factory = make_session_factory(memory_engine)
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def file_engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    """A file-backed async SQLite engine — useful when tests need persistence."""
    db_path = tmp_path / "engine.db"
    engine = make_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()
