from datetime import datetime, timedelta, timezone
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    DistributedJobAttemptRecord,
    DistributedJobRecord,
    WorkerHeartbeatRecord,
)

ACTIVE_JOB_STATUSES = ("queued", "pending", "running", "retrying")


class DistributedJobRepository:
    """Owner/workspace-scoped repository for Phase 6 distributed jobs & workers."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    async def add(self, job: DistributedJobRecord) -> DistributedJobRecord:
        self._session.add(job)
        await self._session.flush()
        await self._session.refresh(job)
        return job

    async def get_by_id(self, job_id: str) -> DistributedJobRecord | None:
        stmt = select(DistributedJobRecord).where(
            DistributedJobRecord.id == job_id,
            DistributedJobRecord.owner_id == self._owner_id,
            DistributedJobRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_active_for_document(self, document_id: str, task_type: str) -> DistributedJobRecord | None:
        stmt = (
            select(DistributedJobRecord)
            .where(
                DistributedJobRecord.owner_id == self._owner_id,
                DistributedJobRecord.workspace_id == self._workspace_id,
                DistributedJobRecord.document_id == document_id,
                DistributedJobRecord.task_type == task_type,
                DistributedJobRecord.status.in_(ACTIVE_JOB_STATUSES),
            )
            .order_by(DistributedJobRecord.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        queue_name: str | None = None,
        task_type: str | None = None,
        document_id: str | None = None,
    ) -> Sequence[DistributedJobRecord]:
        stmt = select(DistributedJobRecord).where(
            DistributedJobRecord.owner_id == self._owner_id,
            DistributedJobRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(DistributedJobRecord.status == status)
        if queue_name:
            stmt = stmt.where(DistributedJobRecord.queue_name == queue_name)
        if task_type:
            stmt = stmt.where(DistributedJobRecord.task_type == task_type)
        if document_id:
            stmt = stmt.where(DistributedJobRecord.document_id == document_id)
        stmt = stmt.order_by(DistributedJobRecord.created_at.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count(
        self,
        *,
        status: str | None = None,
        queue_name: str | None = None,
        task_type: str | None = None,
        document_id: str | None = None,
    ) -> int:
        stmt = select(func.count(DistributedJobRecord.id)).where(
            DistributedJobRecord.owner_id == self._owner_id,
            DistributedJobRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(DistributedJobRecord.status == status)
        if queue_name:
            stmt = stmt.where(DistributedJobRecord.queue_name == queue_name)
        if task_type:
            stmt = stmt.where(DistributedJobRecord.task_type == task_type)
        if document_id:
            stmt = stmt.where(DistributedJobRecord.document_id == document_id)
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def list_attempts(self, job_id: str) -> list[DistributedJobAttemptRecord]:
        stmt = (
            select(DistributedJobAttemptRecord)
            .join(DistributedJobRecord, DistributedJobAttemptRecord.job_id == DistributedJobRecord.id)
            .where(
                DistributedJobAttemptRecord.job_id == job_id,
                DistributedJobRecord.owner_id == self._owner_id,
                DistributedJobRecord.workspace_id == self._workspace_id,
            )
            .order_by(DistributedJobAttemptRecord.attempt_number.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_by_status(self) -> dict[str, int]:
        stmt = (
            select(DistributedJobRecord.status, func.count(DistributedJobRecord.id))
            .where(
                DistributedJobRecord.owner_id == self._owner_id,
                DistributedJobRecord.workspace_id == self._workspace_id,
            )
            .group_by(DistributedJobRecord.status)
        )
        result = await self._session.execute(stmt)
        return {str(row[0]): int(row[1]) for row in result.all()}

    async def count_by_queue_and_status(self) -> list[tuple[str, str, int]]:
        stmt = (
            select(
                DistributedJobRecord.queue_name,
                DistributedJobRecord.status,
                func.count(DistributedJobRecord.id),
            )
            .where(
                DistributedJobRecord.owner_id == self._owner_id,
                DistributedJobRecord.workspace_id == self._workspace_id,
            )
            .group_by(DistributedJobRecord.queue_name, DistributedJobRecord.status)
        )
        result = await self._session.execute(stmt)
        return [(str(r[0]), str(r[1]), int(r[2])) for r in result.all()]

    async def avg_execution_duration_ms(self) -> float | None:
        stmt = select(func.avg(DistributedJobRecord.execution_duration_ms)).where(
            DistributedJobRecord.owner_id == self._owner_id,
            DistributedJobRecord.workspace_id == self._workspace_id,
            DistributedJobRecord.execution_duration_ms.is_not(None),
        )
        result = await self._session.execute(stmt)
        val = result.scalar_one()
        return round(float(val), 2) if val is not None else None

    async def count_retried_jobs(self) -> int:
        stmt = select(func.count(DistributedJobRecord.id)).where(
            DistributedJobRecord.owner_id == self._owner_id,
            DistributedJobRecord.workspace_id == self._workspace_id,
            DistributedJobRecord.attempt_count > 1,
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def find_stale_running_jobs(self, *, stale_seconds: int) -> list[DistributedJobRecord]:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=stale_seconds)
        stmt = select(DistributedJobRecord).where(
            DistributedJobRecord.owner_id == self._owner_id,
            DistributedJobRecord.workspace_id == self._workspace_id,
            DistributedJobRecord.status == "running",
            func.coalesce(DistributedJobRecord.last_heartbeat_at, DistributedJobRecord.started_at, DistributedJobRecord.created_at) < cutoff,
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_workers(self) -> list[WorkerHeartbeatRecord]:
        stmt = select(WorkerHeartbeatRecord).order_by(WorkerHeartbeatRecord.last_heartbeat_at.desc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
