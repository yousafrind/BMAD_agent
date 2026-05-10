"""Async SQLAlchemy session factory."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_engine(db_url: str, *, echo: bool = False) -> AsyncEngine:
    """Build an AsyncEngine for the given URL.

    The same definitions work on Postgres later — only the URL changes.
    """
    return create_async_engine(db_url, echo=echo, future=True)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@asynccontextmanager
async def get_async_session(db_url: str) -> AsyncIterator[AsyncSession]:
    """Async context manager yielding a single session, committing on exit."""
    engine = make_engine(db_url)
    factory = make_session_factory(engine)
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await engine.dispose()
