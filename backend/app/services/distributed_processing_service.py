from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, NotFoundException
from app.core.logging import get_logger
from app.infrastructure.database.models import DistributedJobRecord
from app.infrastructure.database.redis_store import RedisCacheStore
from app.infrastructure.tasks.celery_queue import CeleryTaskQueue
from app.repositories.distributed_job_repository import DistributedJobRepository
from app.repositories.document_repository import DocumentRepository
from app.schemas.distributed import (
    BatchDistributedSubmitResponse,
    BatchSubmitItemResult,
    DistributedJobAttemptListResponse,
    DistributedJobAttemptResponse,
    DistributedJobListResponse,
    DistributedJobResponse,
    DistributedMetricsResponse,
    QueueStatsResponse,
    StaleJobRecoveryResponse,
    SubmitBatchDistributedProcessRequest,
    SubmitDistributedProcessRequest,
    WorkerStatusResponse,
    WorkersHealthResponse,
)
from app.services.file_validation_service import validate_scope_identifier

logger = get_logger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_job_id() -> str:
    return f"djob_{uuid4().hex}"


class DistributedProcessingService:
    """Manages distributed Celery job submission, retries, cancellation, and monitoring."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        task_queue: CeleryTaskQueue | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._queue = task_queue or CeleryTaskQueue()
        self._jobs = DistributedJobRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._documents = DocumentRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)

    def _task_name_for_queue(self, queue_name: str) -> str:
        if queue_name == "priority":
            return "rk_grid.tasks.process_document_priority"
        return "rk_grid.tasks.process_document"

    async def submit_process_job(
        self,
        payload: SubmitDistributedProcessRequest,
        *,
        allow_duplicate_response: bool = True,
    ) -> tuple[DistributedJobResponse, bool]:
        """Submit a document processing task to Celery with duplicate active-job prevention."""
        doc = await self._documents.get_by_id(payload.document_id)
        if doc is None:
            raise NotFoundException(f"Document '{payload.document_id}' not found.")

        task_type = "process_document"
        existing = await self._jobs.find_active_for_document(doc.id, task_type)
        if existing is not None:
            if allow_duplicate_response:
                return DistributedJobResponse.model_validate(existing), True
            raise AppException(
                message=f"An active processing job ({existing.id}) already exists for this document.",
                code="DUPLICATE_ACTIVE_JOB",
                status_code=409,
            )

        job_id = _new_job_id()
        proc_opts: dict[str, Any] = {}
        if payload.chunk_size is not None:
            proc_opts["chunk_size"] = payload.chunk_size
        if payload.chunk_overlap is not None:
            proc_opts["chunk_overlap"] = payload.chunk_overlap
        if payload.min_chunk_size is not None:
            proc_opts["min_chunk_size"] = payload.min_chunk_size

        job = DistributedJobRecord(
            id=job_id,
            document_id=doc.id,
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            task_type=task_type,
            queue_name=payload.queue_name,
            priority=payload.priority,
            status="queued",
            stage="queued",
            progress_percent=0,
            attempt_count=0,
            max_attempts=self._settings.celery_max_retry_attempts,
            payload_json={"document_id": doc.id, "processing_options": proc_opts},
        )
        await self._jobs.add(job)
        await self._session.commit()

        task_name = self._task_name_for_queue(payload.queue_name)
        try:
            dispatch = await self._queue.enqueue(
                task_name,
                {
                    "job_id": job_id,
                    "document_id": doc.id,
                    "owner_id": self._owner_id,
                    "workspace_id": self._workspace_id,
                    "processing_options": proc_opts,
                },
                queue=payload.queue_name,
                priority=payload.priority,
            )
            job.celery_task_id = dispatch.task_id
            await self._session.commit()
            await self._session.refresh(job)
        except Exception as exc:
            job.status = "failed"
            job.stage = "enqueue_failed"
            job.error_category = "BROKER_UNAVAILABLE"
            job.error_message = f"Failed to enqueue task: {type(exc).__name__}"
            job.completed_at = _utc_now()
            await self._session.commit()
            await self._session.refresh(job)
            logger.error("Failed to enqueue job %s: %s", job_id, type(exc).__name__)
            raise AppException(
                message="Task broker unavailable; job recorded as failed and can be retried.",
                code="BROKER_UNAVAILABLE",
                status_code=503,
            ) from exc

        logger.info(
            "Queued distributed job %s (task=%s, queue=%s, doc=%s)",
            job.id,
            job.celery_task_id,
            job.queue_name,
            doc.id,
        )
        return DistributedJobResponse.model_validate(job), False

    async def submit_batch_jobs(
        self,
        payload: SubmitBatchDistributedProcessRequest,
    ) -> BatchDistributedSubmitResponse:
        results: list[BatchSubmitItemResult] = []
        submitted = 0
        deduplicated = 0
        rejected = 0

        for doc_id in payload.document_ids:
            try:
                single = SubmitDistributedProcessRequest(
                    document_id=doc_id,
                    queue_name=payload.queue_name,
                    priority=payload.priority,
                    chunk_size=payload.chunk_size,
                    chunk_overlap=payload.chunk_overlap,
                    min_chunk_size=payload.min_chunk_size,
                )
                job_resp, is_dup = await self.submit_process_job(single)
                if is_dup:
                    deduplicated += 1
                    results.append(
                        BatchSubmitItemResult(
                            document_id=doc_id,
                            accepted=True,
                            deduplicated=True,
                            message="Active job already exists for this document.",
                            job=job_resp,
                        )
                    )
                else:
                    submitted += 1
                    results.append(
                        BatchSubmitItemResult(
                            document_id=doc_id,
                            accepted=True,
                            deduplicated=False,
                            message="Job queued successfully.",
                            job=job_resp,
                        )
                    )
            except (NotFoundException, AppException) as exc:
                rejected += 1
                results.append(
                    BatchSubmitItemResult(
                        document_id=doc_id,
                        accepted=False,
                        deduplicated=False,
                        message=exc.message,
                        job=None,
                    )
                )

        return BatchDistributedSubmitResponse(
            total_requested=len(payload.document_ids),
            submitted=submitted,
            deduplicated=deduplicated,
            rejected=rejected,
            results=results,
        )

    async def list_jobs(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        queue_name: str | None = None,
        task_type: str | None = None,
        document_id: str | None = None,
    ) -> DistributedJobListResponse:
        items = await self._jobs.list_all(
            limit=limit,
            offset=offset,
            status=status,
            queue_name=queue_name,
            task_type=task_type,
            document_id=document_id,
        )
        total = await self._jobs.count(
            status=status,
            queue_name=queue_name,
            task_type=task_type,
            document_id=document_id,
        )
        return DistributedJobListResponse(
            items=[DistributedJobResponse.model_validate(j) for j in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_job(self, job_id: str) -> DistributedJobResponse:
        job = await self._jobs.get_by_id(job_id)
        if job is None:
            raise NotFoundException(f"Distributed job '{job_id}' not found.")
        return DistributedJobResponse.model_validate(job)

    async def get_job_attempts(self, job_id: str) -> DistributedJobAttemptListResponse:
        job = await self._jobs.get_by_id(job_id)
        if job is None:
            raise NotFoundException(f"Distributed job '{job_id}' not found.")
        attempts = await self._jobs.list_attempts(job_id)
        return DistributedJobAttemptListResponse(
            job_id=job_id,
            items=[DistributedJobAttemptResponse.model_validate(a) for a in attempts],
        )

    async def retry_job(self, job_id: str) -> DistributedJobResponse:
        job = await self._jobs.get_by_id(job_id)
        if job is None:
            raise NotFoundException(f"Distributed job '{job_id}' not found.")
        if job.status not in {"failed", "cancelled"}:
            raise AppException(
                message=f"Only failed or cancelled jobs can be retried (current status: {job.status}).",
                code="JOB_NOT_RETRYABLE",
                status_code=409,
            )
        if job.attempt_count >= job.max_attempts:
            raise AppException(
                message=f"Maximum retry attempts ({job.max_attempts}) reached.",
                code="MAX_RETRIES_EXCEEDED",
                status_code=409,
            )

        job.status = "queued"
        job.stage = "queued"
        job.cancel_requested = False
        job.error_category = None
        job.error_message = None
        job.completed_at = None
        job.next_retry_at = None
        await self._session.commit()

        task_name = self._task_name_for_queue(job.queue_name)
        proc_opts = (job.payload_json or {}).get("processing_options") or {}
        try:
            dispatch = await self._queue.enqueue(
                task_name,
                {
                    "job_id": job.id,
                    "document_id": job.document_id,
                    "owner_id": self._owner_id,
                    "workspace_id": self._workspace_id,
                    "processing_options": proc_opts,
                },
                queue=job.queue_name,
                priority=job.priority,
            )
            job.celery_task_id = dispatch.task_id
            await self._session.commit()
            await self._session.refresh(job)
        except Exception as exc:
            job.status = "failed"
            job.stage = "enqueue_failed"
            job.error_category = "BROKER_UNAVAILABLE"
            job.error_message = f"Failed to re-enqueue task: {type(exc).__name__}"
            job.completed_at = _utc_now()
            await self._session.commit()
            await self._session.refresh(job)
            raise AppException(
                message="Task broker unavailable while retrying job.",
                code="BROKER_UNAVAILABLE",
                status_code=503,
            ) from exc

        return DistributedJobResponse.model_validate(job)

    async def cancel_job(self, job_id: str) -> DistributedJobResponse:
        job = await self._jobs.get_by_id(job_id)
        if job is None:
            raise NotFoundException(f"Distributed job '{job_id}' not found.")
        if job.status in {"completed", "failed", "cancelled"}:
            raise AppException(
                message=f"Job cannot be cancelled in state '{job.status}'.",
                code="JOB_NOT_CANCELLABLE",
                status_code=409,
            )

        job.cancel_requested = True
        if job.status in {"queued", "pending", "retrying"}:
            if job.celery_task_id:
                try:
                    self._queue.revoke(job.celery_task_id, terminate=False)
                except Exception:
                    pass
            job.status = "cancelled"
            job.stage = "cancelled"
            job.completed_at = _utc_now()
        else:
            # Running job: mark cancel_requested so worker exits cleanly at safe checkpoint
            job.stage = "cancelling"

        await self._session.commit()
        await self._session.refresh(job)
        return DistributedJobResponse.model_validate(job)

    async def recover_stale_jobs(self) -> StaleJobRecoveryResponse:
        stale = await self._jobs.find_stale_running_jobs(
            stale_seconds=self._settings.celery_stale_job_timeout_seconds
        )
        recovered_ids: list[str] = []
        now = _utc_now()
        for job in stale:
            job.status = "failed"
            job.stage = "stale_recovered"
            job.error_category = "STALE_WORKER_HEARTBEAT"
            job.error_message = "Job exceeded stale heartbeat timeout and was marked failed for safe retry."
            job.completed_at = now
            recovered_ids.append(job.id)
        if recovered_ids:
            await self._session.commit()
        return StaleJobRecoveryResponse(
            recovered_count=len(recovered_ids),
            recovered_job_ids=recovered_ids,
        )

    async def get_queue_stats(self) -> QueueStatsResponse:
        rows = await self._jobs.count_by_queue_and_status()
        queues: dict[str, dict[str, int]] = {
            q: {} for q in ("default", "ingestion", "processing", "priority")
        }
        total_queued = 0
        total_running = 0
        total_retrying = 0
        for q_name, st, cnt in rows:
            queues.setdefault(q_name, {})[st] = cnt
            if st in {"queued", "pending"}:
                total_queued += cnt
            elif st == "running":
                total_running += cnt
            elif st == "retrying":
                total_retrying += cnt
        return QueueStatsResponse(
            queues=queues,
            total_queued=total_queued,
            total_running=total_running,
            total_retrying=total_retrying,
        )

    async def get_workers_health(self) -> WorkersHealthResponse:
        broker_ok = False
        redis_cache = RedisCacheStore(self._settings.redis_url) if self._settings.redis_configured else None
        if redis_cache is not None:
            try:
                broker_ok = await redis_cache.ping()
            finally:
                await redis_cache.close()

        records = await self._jobs.list_workers()
        now = _utc_now()
        workers: list[WorkerStatusResponse] = []
        active_workers = 0
        for rec in records:
            age_s = (now - rec.last_heartbeat_at).total_seconds() if rec.last_heartbeat_at else 9999
            is_live = age_s <= 120
            if is_live:
                active_workers += 1
            resp = WorkerStatusResponse.model_validate(rec)
            resp.is_live = is_live
            workers.append(resp)

        return WorkersHealthResponse(
            total_workers=len(workers),
            active_workers=active_workers,
            available_workers=sum(1 for w in workers if w.is_live and w.active_tasks < w.concurrency),
            broker_reachable=broker_ok,
            workers=workers,
        )

    async def get_metrics(self) -> DistributedMetricsResponse:
        by_status = await self._jobs.count_by_status()
        total_jobs = sum(by_status.values())
        avg_exec = await self._jobs.avg_execution_duration_ms()
        retried = await self._jobs.count_retried_jobs()
        workers = await self.get_workers_health()
        return DistributedMetricsResponse(
            workspace_id=self._workspace_id,
            total_jobs=total_jobs,
            jobs_by_status=by_status,
            total_completed=by_status.get("completed", 0),
            total_failed=by_status.get("failed", 0),
            total_retried_jobs=retried,
            avg_execution_duration_ms=avg_exec,
            avg_queue_wait_ms=None,
            active_workers=workers.active_workers,
            total_workers=workers.total_workers,
        )
