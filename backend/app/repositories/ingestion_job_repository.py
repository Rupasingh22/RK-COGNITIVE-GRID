from datetime import datetime
from typing import Optional, Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import IngestionJobRecord
from app.repositories.base import BaseRepository


class IngestionJobRepository(BaseRepository[IngestionJobRecord, str]):
    """Async SQLAlchemy repository for ingestion jobs isolated by owner/workspace."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    async def get_by_id(self, entity_id: str) -> Optional[IngestionJobRecord]:
        stmt = select(IngestionJobRecord).where(
            IngestionJobRecord.id == entity_id,
            IngestionJobRecord.owner_id == self._owner_id,
            IngestionJobRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        status: str | None = None,
    ) -> Sequence[IngestionJobRecord]:
        stmt = select(IngestionJobRecord).where(
            IngestionJobRecord.owner_id == self._owner_id,
            IngestionJobRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(IngestionJobRecord.status == status)
        stmt = stmt.order_by(IngestionJobRecord.created_at.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count(self, *, status: str | None = None) -> int:
        stmt = select(func.count(IngestionJobRecord.id)).where(
            IngestionJobRecord.owner_id == self._owner_id,
            IngestionJobRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(IngestionJobRecord.status == status)
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def count_by_status(self) -> dict[str, int]:
        stmt = (
            select(IngestionJobRecord.status, func.count(IngestionJobRecord.id))
            .where(
                IngestionJobRecord.owner_id == self._owner_id,
                IngestionJobRecord.workspace_id == self._workspace_id,
            )
            .group_by(IngestionJobRecord.status)
        )
        result = await self._session.execute(stmt)
        return {str(row[0]): int(row[1]) for row in result.all()}

    async def count_duplicates(self) -> int:
        stmt = select(func.count(IngestionJobRecord.id)).where(
            IngestionJobRecord.owner_id == self._owner_id,
            IngestionJobRecord.workspace_id == self._workspace_id,
            IngestionJobRecord.is_duplicate.is_(True),
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def add(self, entity: IngestionJobRecord) -> IngestionJobRecord:
        if entity.owner_id != self._owner_id or entity.workspace_id != self._workspace_id:
            raise ValueError("Ingestion job ownership/workspace does not match repository scope.")
        self._session.add(entity)
        await self._session.flush()
        await self._session.refresh(entity)
        return entity

    async def update_state(
        self,
        job_id: str,
        *,
        status: str,
        stage: str,
        document_id: str | None = None,
        is_duplicate: bool | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        attempt_count: int | None = None,
    ) -> Optional[IngestionJobRecord]:
        job = await self.get_by_id(job_id)
        if job is None:
            return None
        job.status = status
        job.stage = stage
        if document_id is not None:
            job.document_id = document_id
        if is_duplicate is not None:
            job.is_duplicate = is_duplicate
        job.error_code = error_code
        job.error_message = error_message
        if started_at is not None:
            job.started_at = started_at
        if completed_at is not None:
            job.completed_at = completed_at
        if attempt_count is not None:
            job.attempt_count = attempt_count
        await self._session.flush()
        await self._session.refresh(job)
        return job

    async def delete(self, entity_id: str) -> bool:
        stmt = delete(IngestionJobRecord).where(
            IngestionJobRecord.id == entity_id,
            IngestionJobRecord.owner_id == self._owner_id,
            IngestionJobRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return (result.rowcount or 0) > 0
