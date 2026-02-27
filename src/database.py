"""
Async database engine and session factory.

Uses SQLite + aiosqlite for portability. Swap DATABASE_URL to
``postgresql+asyncpg://...`` and install ``asyncpg`` to target PostgreSQL
without any other code changes.
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

DATABASE_URL = "sqlite+aiosqlite:///./energy_assets.db"

engine = create_async_engine(
    DATABASE_URL,
    echo=False,           # Set True to log all SQL statements during development
    pool_pre_ping=True,   # Verify connections before use (important for long-lived processes)
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Keep ORM objects usable after commit without re-query
    autoflush=False,
    autocommit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that yields a database session per request.

    The session is always closed in the finally block, whether the request
    succeeds or raises an exception.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
