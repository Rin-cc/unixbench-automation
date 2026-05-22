"""Database initialization and session management."""

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from pathlib import Path

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for database models."""
    pass


# Global instances
_engine = None
_session_maker = None


async def get_session_maker():
    """Get or create session maker."""
    global _engine, _session_maker

    if _session_maker is None:
        settings = get_settings()
        settings.data_dir.mkdir(parents=True, exist_ok=True)

        _engine = create_async_engine(
            settings.database_url,
            echo=settings.debug
        )

        _session_maker = async_sessionmaker(
            _engine,
            class_=AsyncSession,
            expire_on_commit=False
        )

        # Create tables
        async with _engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    return _session_maker


async def init_db():
    """Initialize database - called on startup."""
    await get_session_maker()


async def get_session():
    """Dependency for getting database session."""
    maker = await get_session_maker()
    async with maker() as session:
        yield session
