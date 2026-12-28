from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings
from app.infrastructure.database.interfaces import DatabaseConnection


class PostgresDatabaseAdapter(DatabaseConnection):
    """Async SQLAlchemy adapter for PostgreSQL 16 (+ pgvector)."""

    def __init__(self, database_url: str) -> None:
        self._database_url = database_url
        self._engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            self._engine = create_async_engine(
                self._database_url,
                pool_pre_ping=True,
                pool_size=3,
                max_overflow=2,
            )
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        if self._session_factory is None:
            self._session_factory = async_sessionmaker(
                bind=self.engine,
                class_=AsyncSession,
                expire_on_commit=False,
            )
        return self._session_factory

    async def connect(self) -> None:
        _ = self.engine

    async def disconnect(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._session_factory = None

    async def ping(self) -> bool:
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def has_pgvector(self) -> bool:
        try:
            async with self.engine.connect() as conn:
                result = await conn.execute(
                    text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                )
                return result.scalar() == 1
        except Exception:
            return False


_default_adapter: PostgresDatabaseAdapter | None = None


def get_postgres_adapter(settings: Settings | None = None) -> PostgresDatabaseAdapter:
    global _default_adapter
    if _default_adapter is None:
        cfg = settings or get_settings()
        _default_adapter = PostgresDatabaseAdapter(cfg.resolved_database_url)
    return _default_adapter


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async SQLAlchemy session."""
    adapter = get_postgres_adapter()
    async with adapter.session_factory() as session:
        yield session
