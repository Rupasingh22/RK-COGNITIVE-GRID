from typing import Optional, Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import DataSourceRecord
from app.repositories.base import BaseRepository


class DataSourceRepository(BaseRepository[DataSourceRecord, str]):
    """Async SQLAlchemy repository for registered data sources isolated by owner/workspace."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    async def get_by_id(self, entity_id: str) -> Optional[DataSourceRecord]:
        stmt = select(DataSourceRecord).where(
            DataSourceRecord.id == entity_id,
            DataSourceRecord.owner_id == self._owner_id,
            DataSourceRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> Sequence[DataSourceRecord]:
        stmt = (
            select(DataSourceRecord)
            .where(
                DataSourceRecord.owner_id == self._owner_id,
                DataSourceRecord.workspace_id == self._workspace_id,
            )
            .order_by(DataSourceRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count(self) -> int:
        stmt = select(func.count(DataSourceRecord.id)).where(
            DataSourceRecord.owner_id == self._owner_id,
            DataSourceRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def add(self, entity: DataSourceRecord) -> DataSourceRecord:
        if entity.owner_id != self._owner_id or entity.workspace_id != self._workspace_id:
            raise ValueError("Data source ownership/workspace does not match repository scope.")
        self._session.add(entity)
        await self._session.flush()
        await self._session.refresh(entity)
        return entity

    async def delete(self, entity_id: str) -> bool:
        stmt = delete(DataSourceRecord).where(
            DataSourceRecord.id == entity_id,
            DataSourceRecord.owner_id == self._owner_id,
            DataSourceRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return (result.rowcount or 0) > 0
