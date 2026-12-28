from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    MultimodalAssetRecord,
    MultimodalContentRecord,
    MultimodalProcessingJobRecord,
    MultimodalSegmentRecord,
)


class MultimodalRepository:
    """Owner/workspace-isolated PostgreSQL repository for Phase 10 multimodal records."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    # --- Jobs ---
    async def add_job(self, job: MultimodalProcessingJobRecord) -> MultimodalProcessingJobRecord:
        self._session.add(job)
        await self._session.flush()
        await self._session.refresh(job)
        return job

    async def get_job(self, job_id: str) -> MultimodalProcessingJobRecord | None:
        stmt = select(MultimodalProcessingJobRecord).where(
            MultimodalProcessingJobRecord.id == job_id,
            MultimodalProcessingJobRecord.owner_id == self._owner_id,
            MultimodalProcessingJobRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_latest_job_for_document(self, document_id: str) -> MultimodalProcessingJobRecord | None:
        stmt = (
            select(MultimodalProcessingJobRecord)
            .where(
                MultimodalProcessingJobRecord.document_id == document_id,
                MultimodalProcessingJobRecord.owner_id == self._owner_id,
                MultimodalProcessingJobRecord.workspace_id == self._workspace_id,
            )
            .order_by(MultimodalProcessingJobRecord.created_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_jobs(
        self,
        *,
        status: str | None = None,
        media_type: str | None = None,
        limit: int = 50,
    ) -> list[MultimodalProcessingJobRecord]:
        stmt = select(MultimodalProcessingJobRecord).where(
            MultimodalProcessingJobRecord.owner_id == self._owner_id,
            MultimodalProcessingJobRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(MultimodalProcessingJobRecord.status == status)
        if media_type:
            stmt = stmt.where(MultimodalProcessingJobRecord.media_type == media_type)
        stmt = stmt.order_by(MultimodalProcessingJobRecord.created_at.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    # --- Content / Assets / Segments ---
    async def clear_document_outputs(self, document_id: str) -> None:
        for model in (MultimodalContentRecord, MultimodalAssetRecord, MultimodalSegmentRecord):
            await self._session.execute(
                delete(model).where(
                    model.document_id == document_id,
                    model.owner_id == self._owner_id,
                    model.workspace_id == self._workspace_id,
                )
            )
        await self._session.flush()

    async def add_content(self, rec: MultimodalContentRecord) -> MultimodalContentRecord:
        self._session.add(rec)
        await self._session.flush()
        return rec

    async def list_content(
        self,
        document_id: str,
        *,
        content_type: str | None = None,
    ) -> list[MultimodalContentRecord]:
        stmt = select(MultimodalContentRecord).where(
            MultimodalContentRecord.document_id == document_id,
            MultimodalContentRecord.owner_id == self._owner_id,
            MultimodalContentRecord.workspace_id == self._workspace_id,
        )
        if content_type:
            stmt = stmt.where(MultimodalContentRecord.content_type == content_type)
        stmt = stmt.order_by(MultimodalContentRecord.created_at.asc())
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_assets(self, document_id: str) -> list[MultimodalAssetRecord]:
        stmt = select(MultimodalAssetRecord).where(
            MultimodalAssetRecord.document_id == document_id,
            MultimodalAssetRecord.owner_id == self._owner_id,
            MultimodalAssetRecord.workspace_id == self._workspace_id,
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_segments(
        self,
        document_id: str,
        *,
        segment_type: str | None = None,
    ) -> list[MultimodalSegmentRecord]:
        stmt = select(MultimodalSegmentRecord).where(
            MultimodalSegmentRecord.document_id == document_id,
            MultimodalSegmentRecord.owner_id == self._owner_id,
            MultimodalSegmentRecord.workspace_id == self._workspace_id,
        )
        if segment_type:
            stmt = stmt.where(MultimodalSegmentRecord.segment_type == segment_type)
        stmt = stmt.order_by(MultimodalSegmentRecord.segment_order.asc())
        return list((await self._session.execute(stmt)).scalars().all())

    # --- Analytics ---
    async def get_analytics(self) -> dict:
        by_media = (
            await self._session.execute(
                select(MultimodalProcessingJobRecord.media_type, func.count(MultimodalProcessingJobRecord.id))
                .where(
                    MultimodalProcessingJobRecord.owner_id == self._owner_id,
                    MultimodalProcessingJobRecord.workspace_id == self._workspace_id,
                )
                .group_by(MultimodalProcessingJobRecord.media_type)
            )
        ).all()
        by_status = (
            await self._session.execute(
                select(MultimodalProcessingJobRecord.status, func.count(MultimodalProcessingJobRecord.id))
                .where(
                    MultimodalProcessingJobRecord.owner_id == self._owner_id,
                    MultimodalProcessingJobRecord.workspace_id == self._workspace_id,
                )
                .group_by(MultimodalProcessingJobRecord.status)
            )
        ).all()
        media_map = {str(r[0]): int(r[1]) for r in by_media}
        status_map = {str(r[0]): int(r[1]) for r in by_status}
        return {
            "total_jobs": sum(status_map.values()),
            "jobs_by_media_type": media_map,
            "jobs_by_status": status_map,
        }
