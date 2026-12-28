from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    ChunkEmbeddingMetaRecord,
    DocumentChunkRecord,
    DocumentRecord,
    EmbeddingJobRecord,
    SearchEventRecord,
)


class SearchRepository:
    """Owner/workspace-isolated PostgreSQL repository for Phase 8 search & embeddings."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    # --- Embedding jobs ---
    async def add_embedding_job(self, job: EmbeddingJobRecord) -> EmbeddingJobRecord:
        self._session.add(job)
        await self._session.flush()
        await self._session.refresh(job)
        return job

    async def get_embedding_job(self, job_id: str) -> EmbeddingJobRecord | None:
        stmt = select(EmbeddingJobRecord).where(
            EmbeddingJobRecord.id == job_id,
            EmbeddingJobRecord.owner_id == self._owner_id,
            EmbeddingJobRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_latest_embedding_job(self, document_id: str) -> EmbeddingJobRecord | None:
        stmt = (
            select(EmbeddingJobRecord)
            .where(
                EmbeddingJobRecord.document_id == document_id,
                EmbeddingJobRecord.owner_id == self._owner_id,
                EmbeddingJobRecord.workspace_id == self._workspace_id,
            )
            .order_by(EmbeddingJobRecord.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_embedding_jobs(
        self,
        *,
        document_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[EmbeddingJobRecord]:
        stmt = select(EmbeddingJobRecord).where(
            EmbeddingJobRecord.owner_id == self._owner_id,
            EmbeddingJobRecord.workspace_id == self._workspace_id,
        )
        if document_id:
            stmt = stmt.where(EmbeddingJobRecord.document_id == document_id)
        if status:
            stmt = stmt.where(EmbeddingJobRecord.status == status)
        stmt = stmt.order_by(EmbeddingJobRecord.created_at.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    # --- Chunk embedding metadata ---
    async def list_chunk_embedding_meta(self, document_id: str) -> list[ChunkEmbeddingMetaRecord]:
        stmt = select(ChunkEmbeddingMetaRecord).where(
            ChunkEmbeddingMetaRecord.document_id == document_id,
            ChunkEmbeddingMetaRecord.owner_id == self._owner_id,
            ChunkEmbeddingMetaRecord.workspace_id == self._workspace_id,
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_embedded_chunks(self, *, synced_only: bool = True) -> int:
        stmt = select(func.count(ChunkEmbeddingMetaRecord.chunk_id)).where(
            ChunkEmbeddingMetaRecord.owner_id == self._owner_id,
            ChunkEmbeddingMetaRecord.workspace_id == self._workspace_id,
        )
        if synced_only:
            stmt = stmt.where(ChunkEmbeddingMetaRecord.synced_to_qdrant.is_(True))
        return int((await self._session.execute(stmt)).scalar_one() or 0)

    async def count_total_chunks(self) -> int:
        stmt = select(func.count(DocumentChunkRecord.id)).where(
            DocumentChunkRecord.owner_id == self._owner_id,
            DocumentChunkRecord.workspace_id == self._workspace_id,
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)

    async def count_total_documents(self) -> int:
        stmt = select(func.count(DocumentRecord.id)).where(
            DocumentRecord.owner_id == self._owner_id,
            DocumentRecord.workspace_id == self._workspace_id,
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)

    # --- Search events & analytics ---
    async def add_search_event(self, event: SearchEventRecord) -> SearchEventRecord:
        self._session.add(event)
        await self._session.flush()
        return event

    async def get_search_event(self, search_id: str) -> SearchEventRecord | None:
        stmt = select(SearchEventRecord).where(
            SearchEventRecord.id == search_id,
            SearchEventRecord.owner_id == self._owner_id,
            SearchEventRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def count_searches_by_method(self) -> dict[str, int]:
        stmt = (
            select(SearchEventRecord.search_method, func.count(SearchEventRecord.id))
            .where(
                SearchEventRecord.owner_id == self._owner_id,
                SearchEventRecord.workspace_id == self._workspace_id,
            )
            .group_by(SearchEventRecord.search_method)
        )
        return {str(row[0]): int(row[1]) for row in (await self._session.execute(stmt)).all()}

    async def avg_search_duration_ms(self) -> float | None:
        stmt = select(func.avg(SearchEventRecord.duration_ms)).where(
            SearchEventRecord.owner_id == self._owner_id,
            SearchEventRecord.workspace_id == self._workspace_id,
        )
        val = (await self._session.execute(stmt)).scalar_one()
        return round(float(val), 2) if val is not None else None

    async def count_failed_searches(self) -> int:
        stmt = select(func.count(SearchEventRecord.id)).where(
            SearchEventRecord.owner_id == self._owner_id,
            SearchEventRecord.workspace_id == self._workspace_id,
            SearchEventRecord.status == "failed",
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)
