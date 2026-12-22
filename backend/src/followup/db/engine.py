"""Connections to Postgres."""

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

type Sessions = async_sessionmaker[AsyncSession]


#: Connections are only held for a few milliseconds at a time, never while waiting for Groq or for mail, so a
#: few serve many jobs. Postgres allows 100 by default, which leaves room for about eight workers.
CONNECTIONS = 10


def connect(url: str) -> AsyncEngine:
    return create_async_engine(url, pool_size=CONNECTIONS // 2, max_overflow=CONNECTIONS // 2, pool_pre_ping=True)


def sessions(engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(engine, expire_on_commit=False)


def listen_url(url: str) -> str:
    """The same database, for asyncpg on its own. LISTEN needs a connection that stays open."""
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)
