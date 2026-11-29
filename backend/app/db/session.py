import ssl
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_engine = None
_sessionmaker = None


def get_engine():
    global _engine, _sessionmaker
    if _engine is None:
        s = get_settings()
        connect_args: dict = {}
        if s.database_requires_ssl:
            connect_args["ssl"] = ssl.create_default_context()
        # Neon's pooler (pgbouncer, transaction mode) does not support prepared statement caching
        connect_args["statement_cache_size"] = 0
        _engine = create_async_engine(
            s.async_database_url, pool_pre_ping=True, pool_size=5, max_overflow=5, connect_args=connect_args
        )
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def sessionmaker() -> async_sessionmaker[AsyncSession]:
    get_engine()
    return _sessionmaker  # type: ignore[return-value]


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session() -> AsyncIterator[AsyncSession]:
    async with session_scope() as s:
        yield s


async def reset_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
