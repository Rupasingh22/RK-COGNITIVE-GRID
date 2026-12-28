from typing import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    DocumentChunkRecord,
    DocumentProcessingRunRecord,
    DocumentSectionRecord,
)


class ProcessingRepository:
    """Async repository for Phase 5 processing runs, sections, and chunks."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    async def add_run(self, run: DocumentProcessingRunRecord) -> DocumentProcessingRunRecord:
        self._session.add(run)
        await self._session.flush()
        await self._session.refresh(run)
        return run

    async def get_latest_run(self, document_id: str) -> DocumentProcessingRunRecord | None:
        stmt = (
            select(DocumentProcessingRunRecord)
            .where(
                DocumentProcessingRunRecord.document_id == document_id,
                DocumentProcessingRunRecord.owner_id == self._owner_id,
                DocumentProcessingRunRecord.workspace_id == self._workspace_id,
            )
            .order_by(DocumentProcessingRunRecord.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def count_runs(self, document_id: str) -> int:
        stmt = select(func.count(DocumentProcessingRunRecord.id)).where(
            DocumentProcessingRunRecord.document_id == document_id,
            DocumentProcessingRunRecord.owner_id == self._owner_id,
            DocumentProcessingRunRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def replace_sections_and_chunks(
        self,
        *,
        document_id: str,
        sections: Sequence[DocumentSectionRecord],
        chunks: Sequence[DocumentChunkRecord],
    ) -> None:
        # Remove prior active sections & chunks atomically to prevent duplicates on reprocessing
        await self._session.execute(
            delete(DocumentChunkRecord).where(
                DocumentChunkRecord.document_id == document_id,
                DocumentChunkRecord.owner_id == self._owner_id,
                DocumentChunkRecord.workspace_id == self._workspace_id,
            )
        )
        await self._session.execute(
            delete(DocumentSectionRecord).where(
                DocumentSectionRecord.document_id == document_id,
                DocumentSectionRecord.owner_id == self._owner_id,
                DocumentSectionRecord.workspace_id == self._workspace_id,
            )
        )
        for sec in sections:
            self._session.add(sec)
        for chk in chunks:
            self._session.add(chk)
        await self._session.flush()

    async def list_sections(
        self,
        document_id: str,
        *,
        section_type: str | None = None,
        page_number: int | None = None,
        sheet_name: str | None = None,
    ) -> list[DocumentSectionRecord]:
        stmt = select(DocumentSectionRecord).where(
            DocumentSectionRecord.document_id == document_id,
            DocumentSectionRecord.owner_id == self._owner_id,
            DocumentSectionRecord.workspace_id == self._workspace_id,
        )
        if section_type:
            stmt = stmt.where(DocumentSectionRecord.section_type == section_type)
        if page_number is not None:
            stmt = stmt.where(DocumentSectionRecord.page_number == page_number)
        if sheet_name:
            stmt = stmt.where(DocumentSectionRecord.sheet_name == sheet_name)
        stmt = stmt.order_by(DocumentSectionRecord.section_order.asc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_chunks(
        self,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DocumentChunkRecord]:
        stmt = (
            select(DocumentChunkRecord)
            .where(
                DocumentChunkRecord.document_id == document_id,
                DocumentChunkRecord.owner_id == self._owner_id,
                DocumentChunkRecord.workspace_id == self._workspace_id,
            )
            .order_by(DocumentChunkRecord.chunk_index.asc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_chunks(self, document_id: str) -> int:
        stmt = select(func.count(DocumentChunkRecord.id)).where(
            DocumentChunkRecord.document_id == document_id,
            DocumentChunkRecord.owner_id == self._owner_id,
            DocumentChunkRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def get_chunk(self, document_id: str, chunk_id: str) -> DocumentChunkRecord | None:
        stmt = select(DocumentChunkRecord).where(
            DocumentChunkRecord.document_id == document_id,
            DocumentChunkRecord.id == chunk_id,
            DocumentChunkRecord.owner_id == self._owner_id,
            DocumentChunkRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()
