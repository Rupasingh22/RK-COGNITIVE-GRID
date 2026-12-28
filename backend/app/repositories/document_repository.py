from typing import Optional, Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import DocumentRecord
from app.repositories.base import BaseRepository


class DocumentRepository(BaseRepository[DocumentRecord, str]):
    """Async SQLAlchemy repository for documents isolated by owner/workspace."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    async def get_by_id(self, entity_id: str) -> Optional[DocumentRecord]:
        stmt = select(DocumentRecord).where(
            DocumentRecord.id == entity_id,
            DocumentRecord.owner_id == self._owner_id,
            DocumentRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_checksum(self, checksum_sha256: str) -> Optional[DocumentRecord]:
        stmt = (
            select(DocumentRecord)
            .where(
                DocumentRecord.owner_id == self._owner_id,
                DocumentRecord.workspace_id == self._workspace_id,
                DocumentRecord.checksum_sha256 == checksum_sha256,
            )
            .order_by(DocumentRecord.created_at.asc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        status: str | None = None,
        file_format: str | None = None,
        source_id: str | None = None,
    ) -> Sequence[DocumentRecord]:
        stmt = select(DocumentRecord).where(
            DocumentRecord.owner_id == self._owner_id,
            DocumentRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(DocumentRecord.status == status)
        if file_format:
            stmt = stmt.where(DocumentRecord.file_format == file_format.lower())
        if source_id:
            stmt = stmt.where(DocumentRecord.source_id == source_id)
        stmt = stmt.order_by(DocumentRecord.created_at.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count(
        self,
        *,
        status: str | None = None,
        file_format: str | None = None,
        source_id: str | None = None,
    ) -> int:
        stmt = select(func.count(DocumentRecord.id)).where(
            DocumentRecord.owner_id == self._owner_id,
            DocumentRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(DocumentRecord.status == status)
        if file_format:
            stmt = stmt.where(DocumentRecord.file_format == file_format.lower())
        if source_id:
            stmt = stmt.where(DocumentRecord.source_id == source_id)
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def total_size_bytes(self) -> int:
        stmt = select(func.coalesce(func.sum(DocumentRecord.size_bytes), 0)).where(
            DocumentRecord.owner_id == self._owner_id,
            DocumentRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def count_by_format(self) -> dict[str, int]:
        stmt = (
            select(DocumentRecord.file_format, func.count(DocumentRecord.id))
            .where(
                DocumentRecord.owner_id == self._owner_id,
                DocumentRecord.workspace_id == self._workspace_id,
            )
            .group_by(DocumentRecord.file_format)
        )
        result = await self._session.execute(stmt)
        return {str(row[0] or "unknown"): int(row[1]) for row in result.all()}

    async def count_by_status(self) -> dict[str, int]:
        stmt = (
            select(DocumentRecord.status, func.count(DocumentRecord.id))
            .where(
                DocumentRecord.owner_id == self._owner_id,
                DocumentRecord.workspace_id == self._workspace_id,
            )
            .group_by(DocumentRecord.status)
        )
        result = await self._session.execute(stmt)
        return {str(row[0]): int(row[1]) for row in result.all()}

    async def add(self, entity: DocumentRecord) -> DocumentRecord:
        if entity.owner_id != self._owner_id or entity.workspace_id != self._workspace_id:
            raise ValueError("Document ownership/workspace does not match repository scope.")
        self._session.add(entity)
        await self._session.flush()
        await self._session.refresh(entity)
        return entity

    async def update_status(
        self,
        document_id: str,
        *,
        status: str,
        error_message: str | None = None,
        latest_job_id: str | None = None,
    ) -> Optional[DocumentRecord]:
        doc = await self.get_by_id(document_id)
        if doc is None:
            return None
        doc.status = status
        doc.error_message = error_message
        if latest_job_id is not None:
            doc.latest_job_id = latest_job_id
        await self._session.flush()
        await self._session.refresh(doc)
        return doc

    async def delete(self, entity_id: str) -> bool:
        stmt = delete(DocumentRecord).where(
            DocumentRecord.id == entity_id,
            DocumentRecord.owner_id == self._owner_id,
            DocumentRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return (result.rowcount or 0) > 0
