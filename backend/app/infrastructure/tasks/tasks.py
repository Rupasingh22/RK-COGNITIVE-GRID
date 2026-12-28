import asyncio
from datetime import datetime, timedelta, timezone
import time
from typing import Any
from uuid import uuid4

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.infrastructure.database.models import (
    DistributedJobAttemptRecord,
    DistributedJobRecord,
    WorkerHeartbeatRecord,
)
from app.infrastructure.tasks.celery_app import celery_app
from app.schemas.processing import ProcessDocumentRequest
from app.services.processing_service import DocumentProcessingService

logger = get_logger(__name__)

# Permanent error codes that should NOT be retried automatically
NON_RETRYABLE_ERROR_CODES = frozenset(
    {
        "UNSUPPORTED_FORMAT",
        "MALFORMED_PDF",
        "MALFORMED_DOCX",
        "MALFORMED_XLSX",
        "MALFORMED_XLS",
        "MALFORMED_CSV",
        "MALFORMED_JSON",
        "BINARY_CONTENT",
        "ENCODING_ERROR",
        "NOT_FOUND",
    }
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_backoff_seconds(attempt_number: int, *, base_seconds: int = 5, max_seconds: int = 120) -> int:
    """Compute bounded exponential backoff delay in seconds."""
    exponent = max(0, attempt_number - 1)
    return min(int(base_seconds * (2**exponent)), int(max_seconds))


def is_recoverable_error(error_code: str | None) -> bool:
    if not error_code:
        return True
    return error_code not in NON_RETRYABLE_ERROR_CODES


async def _upsert_worker_heartbeat(
    session: AsyncSession,
    *,
    worker_name: str,
    status: str = "online",
    queues: list[str] | None = None,
    concurrency: int = 1,
    active_delta: int = 0,
    completed_delta: int = 0,
    failed_delta: int = 0,
) -> None:
    now = _utc_now()
    existing = await session.get(WorkerHeartbeatRecord, worker_name)
    if existing is None:
        record = WorkerHeartbeatRecord(
            worker_name=worker_name,
            status=status,
            queues_json=queues or ["processing", "ingestion", "default", "priority"],
            concurrency=concurrency,
            active_tasks=max(0, active_delta),
            completed_tasks=max(0, completed_delta),
            failed_tasks=max(0, failed_delta),
            last_heartbeat_at=now,
        )
        session.add(record)
    else:
        existing.status = status
        if queues:
            existing.queues_json = queues
        existing.concurrency = concurrency
        existing.active_tasks = max(0, existing.active_tasks + active_delta)
        existing.completed_tasks = max(0, existing.completed_tasks + completed_delta)
        existing.failed_tasks = max(0, existing.failed_tasks + failed_delta)
        existing.last_heartbeat_at = now
    await session.flush()


async def execute_distributed_document_job(
    *,
    job_id: str,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    worker_name: str,
    celery_task_id: str | None = None,
    settings: Settings | None = None,
    database_url: str | None = None,
    processing_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Core async worker execution reusing Phase 5 DocumentProcessingService."""
    cfg = settings or get_settings()
    target_db_url = database_url or cfg.resolved_database_url
    engine = create_async_engine(target_db_url, echo=False, pool_size=2, max_overflow=1)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    t0 = time.monotonic()
    attempt_id = f"att_{uuid4().hex}"
    now = _utc_now()

    try:
        async with session_factory() as session:
            job = await session.get(DistributedJobRecord, job_id)
            if job is None:
                logger.warning("Distributed job %s not found; skipping.", job_id)
                return {"status": "missing", "job_id": job_id}

            # Ownership/workspace guard
            if job.owner_id != owner_id or job.workspace_id != workspace_id:
                logger.error("Scope mismatch for distributed job %s", job_id)
                return {"status": "forbidden", "job_id": job_id}

            # Idempotency & cancellation guards
            if job.status == "completed":
                return {"status": "completed", "job_id": job_id, "idempotent_skip": True}
            if job.cancel_requested or job.status == "cancelled":
                job.status = "cancelled"
                job.stage = "cancelled"
                job.completed_at = now
                await session.commit()
                return {"status": "cancelled", "job_id": job_id}

            next_attempt = job.attempt_count + 1
            job.attempt_count = next_attempt
            job.status = "running"
            job.stage = "extracting"
            job.progress_percent = 15
            job.worker_name = worker_name
            job.celery_task_id = celery_task_id or job.celery_task_id
            job.started_at = job.started_at or now
            job.last_heartbeat_at = now

            attempt = DistributedJobAttemptRecord(
                id=attempt_id,
                job_id=job.id,
                attempt_number=next_attempt,
                celery_task_id=job.celery_task_id,
                worker_name=worker_name,
                status="running",
                started_at=now,
            )
            session.add(attempt)
            await _upsert_worker_heartbeat(
                session,
                worker_name=worker_name,
                concurrency=cfg.celery_worker_concurrency,
                active_delta=1,
            )
            await session.commit()

        # Execute Phase 5 processing pipeline cleanly in its own session
        async with session_factory() as proc_session:
            opts = ProcessDocumentRequest(**(processing_options or {})) if processing_options else None
            proc_service = DocumentProcessingService(
                session=proc_session,
                settings=cfg,
                owner_id=owner_id,
                workspace_id=workspace_id,
            )
            run = await proc_service.process_document(document_id, opts)

        duration_ms = int((time.monotonic() - t0) * 1000)
        done_at = _utc_now()

        async with session_factory() as session:
            job = await session.get(DistributedJobRecord, job_id)
            attempt = await session.get(DistributedJobAttemptRecord, attempt_id)
            if job is None:
                return {"status": "missing", "job_id": job_id}

            job.last_heartbeat_at = done_at
            job.execution_duration_ms = duration_ms

            if job.cancel_requested:
                job.status = "cancelled"
                job.stage = "cancelled"
                job.completed_at = done_at
                if attempt:
                    attempt.status = "cancelled"
                    attempt.execution_duration_ms = duration_ms
                    attempt.completed_at = done_at
                await _upsert_worker_heartbeat(session, worker_name=worker_name, active_delta=-1)
                await session.commit()
                return {"status": "cancelled", "job_id": job_id}

            if run.status == "failed":
                recoverable = is_recoverable_error(run.error_code)
                can_retry = recoverable and job.attempt_count < job.max_attempts
                job.error_category = run.error_code or "EXTRACTION_ERROR"
                job.error_message = run.error_message or "Document processing failed."
                if can_retry:
                    delay = compute_backoff_seconds(
                        job.attempt_count,
                        base_seconds=cfg.celery_retry_backoff_base_seconds,
                        max_seconds=cfg.celery_retry_backoff_max_seconds,
                    )
                    job.status = "retrying"
                    job.stage = "awaiting_retry"
                    job.next_retry_at = done_at + timedelta(seconds=delay)
                    if attempt:
                        attempt.status = "retrying"
                        attempt.error_category = job.error_category
                        attempt.error_message = job.error_message
                        attempt.execution_duration_ms = duration_ms
                        attempt.completed_at = done_at
                    await _upsert_worker_heartbeat(session, worker_name=worker_name, active_delta=-1, failed_delta=1)
                    await session.commit()
                    return {
                        "status": "retrying",
                        "job_id": job_id,
                        "retry_delay_seconds": delay,
                        "error_code": job.error_category,
                    }

                job.status = "failed"
                job.stage = "failed"
                job.completed_at = done_at
                if attempt:
                    attempt.status = "failed"
                    attempt.error_category = job.error_category
                    attempt.error_message = job.error_message
                    attempt.execution_duration_ms = duration_ms
                    attempt.completed_at = done_at
                await _upsert_worker_heartbeat(session, worker_name=worker_name, active_delta=-1, failed_delta=1)
                await session.commit()
                return {
                    "status": "failed",
                    "job_id": job_id,
                    "error_code": job.error_category,
                    "recoverable": recoverable,
                }

            # Completed (or completed_with_warnings)
            job.status = "completed"
            job.stage = "completed"
            job.progress_percent = 100
            job.completed_at = done_at
            job.next_retry_at = None
            job.error_category = None
            job.error_message = None
            job.result_summary_json = {
                "processing_run_id": run.id,
                "processing_status": run.status,
                "section_count": run.section_count,
                "chunk_count": run.chunk_count,
                "word_count": run.word_count,
                "ocr_required": run.ocr_required,
                "warnings_count": len(run.warnings_json or []),
            }
            if attempt:
                attempt.status = "completed"
                attempt.execution_duration_ms = duration_ms
                attempt.completed_at = done_at
            await _upsert_worker_heartbeat(session, worker_name=worker_name, active_delta=-1, completed_delta=1)
            await session.commit()
            logger.info(
                "Distributed job %s completed (doc=%s, chunks=%d, ms=%d, worker=%s)",
                job_id,
                document_id,
                run.chunk_count,
                duration_ms,
                worker_name,
            )
            return {
                "status": "completed",
                "job_id": job_id,
                "processing_run_id": run.id,
                "chunk_count": run.chunk_count,
            }

    except SoftTimeLimitExceeded:
        err_msg = "Task exceeded soft execution time limit."
        logger.warning("Distributed job %s hit soft time limit", job_id)
        async with session_factory() as session:
            job = await session.get(DistributedJobRecord, job_id)
            attempt = await session.get(DistributedJobAttemptRecord, attempt_id)
            if job:
                job.status = "failed"
                job.stage = "timeout"
                job.error_category = "TIMEOUT"
                job.error_message = err_msg
                job.completed_at = _utc_now()
            if attempt:
                attempt.status = "failed"
                attempt.error_category = "TIMEOUT"
                attempt.error_message = err_msg
                attempt.completed_at = _utc_now()
            await _upsert_worker_heartbeat(session, worker_name=worker_name, active_delta=-1, failed_delta=1)
            await session.commit()
        return {"status": "failed", "job_id": job_id, "error_code": "TIMEOUT"}

    except Exception as exc:
        err_msg = f"Worker execution error: {type(exc).__name__}"
        logger.exception("Distributed job %s failed unexpectedly: %s", job_id, type(exc).__name__)
        async with session_factory() as session:
            job = await session.get(DistributedJobRecord, job_id)
            attempt = await session.get(DistributedJobAttemptRecord, attempt_id)
            if job:
                job.status = "failed"
                job.stage = "failed"
                job.error_category = "WORKER_ERROR"
                job.error_message = err_msg
                job.completed_at = _utc_now()
            if attempt:
                attempt.status = "failed"
                attempt.error_category = "WORKER_ERROR"
                attempt.error_message = err_msg
                attempt.completed_at = _utc_now()
            await _upsert_worker_heartbeat(session, worker_name=worker_name, active_delta=-1, failed_delta=1)
            await session.commit()
        return {"status": "failed", "job_id": job_id, "error_code": "WORKER_ERROR"}

    finally:
        await engine.dispose()


@celery_app.task(bind=True, name="rk_grid.tasks.process_document")
def process_document_task(
    self: Any,
    job_id: str,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    processing_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    worker_name = str(getattr(self.request, "hostname", None) or "local-worker")
    task_id = str(getattr(self.request, "id", None) or "")
    result = asyncio.run(
        execute_distributed_document_job(
            job_id=job_id,
            document_id=document_id,
            owner_id=owner_id,
            workspace_id=workspace_id,
            worker_name=worker_name,
            celery_task_id=task_id,
            processing_options=processing_options,
        )
    )
    if result.get("status") == "retrying" and result.get("retry_delay_seconds"):
        raise self.retry(countdown=int(result["retry_delay_seconds"]))
    return result


@celery_app.task(bind=True, name="rk_grid.tasks.process_document_priority")
def process_document_priority_task(
    self: Any,
    job_id: str,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    processing_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return process_document_task(
        job_id=job_id,
        document_id=document_id,
        owner_id=owner_id,
        workspace_id=workspace_id,
        processing_options=processing_options,
    )


@celery_app.task(bind=True, name="rk_grid.tasks.worker_heartbeat")
def worker_heartbeat_task(self: Any) -> dict[str, Any]:
    worker_name = str(getattr(self.request, "hostname", None) or "local-worker")
    cfg = get_settings()

    async def _beat() -> None:
        engine = create_async_engine(cfg.resolved_database_url, echo=False)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                await _upsert_worker_heartbeat(
                    session,
                    worker_name=worker_name,
                    status="online",
                    concurrency=cfg.celery_worker_concurrency,
                )
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_beat())
    return {"worker": worker_name, "status": "online", "timestamp": _utc_now().isoformat()}


async def execute_knowledge_graph_build_job(
    *,
    job_id: str,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    rebuild: bool = False,
    settings: Settings | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Async Celery worker execution for Phase 7 Knowledge Graph construction."""
    from app.infrastructure.database.neo4j_store import Neo4jGraphStore
    from app.services.knowledge_graph.graph_builder import KnowledgeGraphBuilder

    cfg = settings or get_settings()
    target_db_url = database_url or cfg.resolved_database_url
    engine = create_async_engine(target_db_url, echo=False, pool_size=2, max_overflow=1)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    neo4j_store = (
        Neo4jGraphStore(uri=cfg.neo4j_uri, user=cfg.neo4j_user, password=cfg.neo4j_password)
        if cfg.neo4j_configured
        else None
    )
    try:
        async with session_factory() as session:
            builder = KnowledgeGraphBuilder(
                session=session,
                owner_id=owner_id,
                workspace_id=workspace_id,
                neo4j_store=neo4j_store,
            )
            job = await builder.build_for_document(document_id, job_id=job_id, rebuild=rebuild)
            return {
                "job_id": job.id,
                "document_id": document_id,
                "status": job.status,
                "neo4j_synced": job.neo4j_synced,
                "entity_count": job.entity_count,
                "relationship_count": job.relationship_count,
            }
    finally:
        if neo4j_store is not None:
            await neo4j_store.close()
        await engine.dispose()


@celery_app.task(bind=True, name="rk_grid.tasks.build_knowledge_graph")
def build_knowledge_graph_task(
    self: Any,
    job_id: str,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    rebuild: bool = False,
) -> dict[str, Any]:
    return asyncio.run(
        execute_knowledge_graph_build_job(
            job_id=job_id,
            document_id=document_id,
            owner_id=owner_id,
            workspace_id=workspace_id,
            rebuild=rebuild,
        )
    )


async def execute_document_embedding_job(
    *,
    job_id: str,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    rebuild: bool = False,
    settings: Settings | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Async Celery worker execution for Phase 8 document chunk embedding."""
    from app.services.search.embedding_service import EmbeddingGenerationService

    cfg = settings or get_settings()
    target_db_url = database_url or cfg.resolved_database_url
    engine = create_async_engine(target_db_url, echo=False, pool_size=2, max_overflow=1)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as session:
            service = EmbeddingGenerationService(
                session=session,
                settings=cfg,
                owner_id=owner_id,
                workspace_id=workspace_id,
            )
            job = await service.embed_document(document_id, job_id=job_id, rebuild=rebuild)
            return {
                "job_id": job.id,
                "document_id": document_id,
                "status": job.status,
                "processed_chunks": job.processed_chunks,
                "skipped_chunks": job.skipped_chunks,
                "failed_chunks": job.failed_chunks,
            }
    finally:
        await engine.dispose()


@celery_app.task(bind=True, name="rk_grid.tasks.embed_document")
def embed_document_task(
    self: Any,
    job_id: str,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    rebuild: bool = False,
) -> dict[str, Any]:
    return asyncio.run(
        execute_document_embedding_job(
            job_id=job_id,
            document_id=document_id,
            owner_id=owner_id,
            workspace_id=workspace_id,
            rebuild=rebuild,
        )
    )


async def execute_multimodal_document_job(
    *,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    rebuild: bool = False,
    settings: Settings | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Async Celery worker execution for Phase 10 multimodal processing."""
    from app.services.multimodal_service import MultimodalService

    cfg = settings or get_settings()
    target_db_url = database_url or cfg.resolved_database_url
    engine = create_async_engine(target_db_url, echo=False, pool_size=2, max_overflow=1)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as session:
            service = MultimodalService(
                session=session,
                settings=cfg,
                owner_id=owner_id,
                workspace_id=workspace_id,
            )
            job = await service.process_document(document_id, rebuild=rebuild)
            return {"job_id": job.id, "document_id": document_id, "status": job.status, "media_type": job.media_type}
    finally:
        await engine.dispose()


@celery_app.task(bind=True, name="rk_grid.tasks.process_multimodal_document")
def process_multimodal_document_task(
    self: Any,
    document_id: str,
    owner_id: str,
    workspace_id: str,
    rebuild: bool = False,
) -> dict[str, Any]:
    return asyncio.run(
        execute_multimodal_document_job(
            document_id=document_id,
            owner_id=owner_id,
            workspace_id=workspace_id,
            rebuild=rebuild,
        )
    )


async def execute_publish_outbox_batch(*, settings: Settings | None = None, database_url: str | None = None) -> dict[str, int]:
    from app.services.events.event_publisher import TransactionalOutboxPublisher

    cfg = settings or get_settings()
    engine = create_async_engine(database_url or cfg.resolved_database_url, echo=False, pool_size=2, max_overflow=1)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as session:
            pub = TransactionalOutboxPublisher(session)
            return await pub.publish_pending_batch(
                batch_size=cfg.event_outbox_batch_size,
                base_backoff_seconds=cfg.event_retry_backoff_base_seconds,
            )
    finally:
        await engine.dispose()


@celery_app.task(bind=True, name="rk_grid.tasks.publish_pending_outbox_events")
def publish_pending_outbox_events_task(self: Any) -> dict[str, int]:
    return asyncio.run(execute_publish_outbox_batch())


@celery_app.task(bind=True, name="rk_grid.tasks.consume_domain_event")
def consume_domain_event_task(self: Any, envelope_dict: dict[str, Any]) -> dict[str, int]:
    from app.services.events.event_consumer import EventConsumer
    from app.services.events.models import EventEnvelope

    cfg = get_settings()
    envelope = EventEnvelope(**envelope_dict)

    async def _run() -> dict[str, int]:
        engine = create_async_engine(cfg.resolved_database_url, echo=False, pool_size=2, max_overflow=1)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                return await EventConsumer(session, max_attempts=cfg.event_max_retry_attempts).consume(envelope)
        finally:
            await engine.dispose()

    return asyncio.run(_run())


@celery_app.task(bind=True, name="rk_grid.tasks.recover_stale_event_deliveries")
def recover_stale_event_deliveries_task(self: Any) -> dict[str, int]:
    from app.services.events.event_publisher import TransactionalOutboxPublisher

    cfg = get_settings()

    async def _run() -> dict[str, int]:
        engine = create_async_engine(cfg.resolved_database_url, echo=False, pool_size=2, max_overflow=1)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                count = await TransactionalOutboxPublisher(session).recover_stale_claims(
                    stale_seconds=cfg.event_stale_publish_timeout_seconds
                )
                return {"recovered": count}
        finally:
            await engine.dispose()

    return asyncio.run(_run())
