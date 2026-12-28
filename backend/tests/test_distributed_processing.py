import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints.distributed import get_distributed_service
from app.api.v1.endpoints.ingestion import get_ingestion_service
from app.core.config import assert_safe_test_database_url, get_settings
from app.infrastructure.database.models import (
    Base,
    DataSourceRecord,
    DistributedJobAttemptRecord,
    DistributedJobRecord,
    DocumentChunkRecord,
    DocumentProcessingRunRecord,
    DocumentRecord,
    DocumentSectionRecord,
    IngestionJobRecord,
    WorkerHeartbeatRecord,
    WorkspaceRecord,
)
from app.infrastructure.storage.local_storage import LocalFileStorage
from app.infrastructure.tasks import CeleryTaskQueue, TaskDispatchResult, celery_app
from app.infrastructure.tasks.tasks import (
    compute_backoff_seconds,
    execute_distributed_document_job,
    is_recoverable_error,
)
from app.main import app
from app.services.distributed_processing_service import DistributedProcessingService
from app.services.ingestion_service import IngestionService


class FakeTaskQueue(CeleryTaskQueue):
    """In-memory test double capturing dispatched tasks without modifying live queues."""

    def __init__(self) -> None:
        self.dispatched: list[dict[str, Any]] = []
        self.revoked: list[str] = []
        self.fail_enqueue: bool = False

    async def enqueue(
        self,
        task_name: str,
        payload: Mapping[str, Any],
        *,
        queue: str = "processing",
        priority: int = 5,
        task_id: str | None = None,
        countdown: int | None = None,
    ) -> TaskDispatchResult:
        if self.fail_enqueue:
            raise ConnectionError("Simulated Redis broker interruption")
        tid = task_id or f"ctask_{uuid4().hex[:12]}"
        self.dispatched.append(
            {"task_id": tid, "task_name": task_name, "queue": queue, "priority": priority, "payload": dict(payload)}
        )
        return TaskDispatchResult(task_id=tid, task_name=task_name, status="queued")

    def revoke(self, task_id: str, *, terminate: bool = False) -> None:
        self.revoked.append(task_id)


async def _ensure_tables(test_url: str) -> None:
    engine = create_async_engine(test_url, echo=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await engine.dispose()


def test_celery_configuration_and_routing() -> None:
    queue_names = {q.name for q in celery_app.conf.task_queues}
    assert {"default", "ingestion", "processing", "priority"} <= queue_names
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert "rk_grid.tasks.process_document" in celery_app.tasks
    assert "rk_grid.tasks.process_document_priority" in celery_app.tasks
    assert "rk_grid.tasks.worker_heartbeat" in celery_app.tasks
    assert celery_app.conf.task_routes["rk_grid.tasks.process_document"]["queue"] == "processing"
    assert celery_app.conf.task_routes["rk_grid.tasks.process_document_priority"]["queue"] == "priority"


def test_backoff_and_recoverable_error_classification() -> None:
    assert compute_backoff_seconds(1, base_seconds=5, max_seconds=60) == 5
    assert compute_backoff_seconds(2, base_seconds=5, max_seconds=60) == 10
    assert compute_backoff_seconds(3, base_seconds=5, max_seconds=60) == 20
    assert compute_backoff_seconds(10, base_seconds=5, max_seconds=60) == 60
    assert is_recoverable_error("MALFORMED_PDF") is False
    assert is_recoverable_error("UNSUPPORTED_FORMAT") is False
    assert is_recoverable_error("BROKER_UNAVAILABLE") is True
    assert is_recoverable_error("PROCESSING_TIMEOUT") is True


@pytest.fixture
def dist_env(tmp_path: Path):
    settings = get_settings()
    test_url = settings.resolved_test_database_url
    assert_safe_test_database_url(settings.resolved_database_url, test_url)
    asyncio.run(_ensure_tables(test_url))

    upload_dir = tmp_path / "uploads"
    processed_dir = tmp_path / "processed"
    test_settings = settings.model_copy(
        update={
            "local_storage_path": str(upload_dir),
            "processed_storage_path": str(processed_dir),
            "celery_max_retry_attempts": 2,
            "celery_stale_job_timeout_seconds": 60,
        }
    )
    prefix = f"p6test_{uuid4().hex[:8]}"
    worker_name = f"worker-{prefix}"
    scope = {"owner": f"{prefix}_owner_a", "workspace": f"{prefix}_ws_a"}
    fake_queue = FakeTaskQueue()
    storage = LocalFileStorage(upload_dir)

    async def _override_ingestion() -> AsyncIterator[IngestionService]:
        engine = create_async_engine(test_url, echo=False)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                yield IngestionService(
                    session=session,
                    settings=test_settings,
                    owner_id=scope["owner"],
                    workspace_id=scope["workspace"],
                    storage=storage,
                    cache=None,
                )
        finally:
            await engine.dispose()

    async def _override_distributed() -> AsyncIterator[DistributedProcessingService]:
        engine = create_async_engine(test_url, echo=False)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                yield DistributedProcessingService(
                    session=session,
                    settings=test_settings,
                    owner_id=scope["owner"],
                    workspace_id=scope["workspace"],
                    task_queue=fake_queue,
                )
        finally:
            await engine.dispose()

    app.dependency_overrides[get_ingestion_service] = _override_ingestion
    app.dependency_overrides[get_distributed_service] = _override_distributed
    try:
        with TestClient(app) as client:
            yield client, scope, prefix, worker_name, fake_queue, test_settings, test_url
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_distributed_service, None)

        async def _cleanup() -> None:
            engine = create_async_engine(test_url, echo=False)
            try:
                async with engine.begin() as conn:
                    await conn.execute(delete(WorkerHeartbeatRecord).where(WorkerHeartbeatRecord.worker_name == worker_name))
                    for model in (
                        DocumentChunkRecord,
                        DocumentSectionRecord,
                        DocumentProcessingRunRecord,
                        DistributedJobRecord,
                        IngestionJobRecord,
                        DocumentRecord,
                        DataSourceRecord,
                        WorkspaceRecord,
                    ):
                        await conn.execute(delete(model).where(model.owner_id.like(f"{prefix}%")))
            finally:
                await engine.dispose()

        asyncio.run(_cleanup())


def test_distributed_lifecycle_idempotency_retry_cancel_and_isolation(dist_env) -> None:
    client, scope, prefix, worker_name, fake_queue, test_settings, test_url = dist_env

    # 1. Upload two documents
    u1 = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("doc1.txt", b"Distributed task paragraph one.\n\nParagraph two with details.", "text/plain")},
    )
    u2 = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("doc2.txt", b"Second document for batch queue testing.", "text/plain")},
    )
    doc1_id = u1.json()["document"]["id"]
    doc2_id = u2.json()["document"]["id"]

    # 2. Submit single job + duplicate prevention
    sub1 = client.post("/api/v1/distributed/jobs/process", json={"document_id": doc1_id, "queue_name": "priority", "priority": 9})
    assert sub1.status_code == 202
    job1 = sub1.json()
    assert job1["queue_name"] == "priority"
    assert job1["status"] == "queued"

    sub1_dup = client.post("/api/v1/distributed/jobs/process", json={"document_id": doc1_id})
    assert sub1_dup.status_code == 202
    assert sub1_dup.json()["id"] == job1["id"]  # active job deduplicated

    # 3. Execute worker coroutine reusing Phase 5 pipeline
    exec_res = asyncio.run(
        execute_distributed_document_job(
            job_id=job1["id"],
            document_id=doc1_id,
            owner_id=scope["owner"],
            workspace_id=scope["workspace"],
            worker_name=worker_name,
            celery_task_id=job1["celery_task_id"],
            settings=test_settings,
            database_url=test_url,
        )
    )
    assert exec_res["status"] == "completed"
    assert exec_res["chunk_count"] >= 1

    # Idempotent re-execution skips cleanly
    exec_again = asyncio.run(
        execute_distributed_document_job(
            job_id=job1["id"],
            document_id=doc1_id,
            owner_id=scope["owner"],
            workspace_id=scope["workspace"],
            worker_name=worker_name,
            settings=test_settings,
            database_url=test_url,
        )
    )
    assert exec_again["idempotent_skip"] is True

    # Completed job cannot be cancelled or retried
    assert client.post(f"/api/v1/distributed/jobs/{job1['id']}/cancel").status_code == 409
    assert client.post(f"/api/v1/distributed/jobs/{job1['id']}/retry").status_code == 409

    # Attempt history persisted
    attempts = client.get(f"/api/v1/distributed/jobs/{job1['id']}/attempts")
    assert attempts.status_code == 200
    assert len(attempts.json()["items"]) == 1
    assert attempts.json()["items"][0]["status"] == "completed"

    # 4. Batch submit (doc1 already completed -> new job, doc2 -> new job, missing -> rejected)
    batch = client.post(
        "/api/v1/distributed/jobs/process/batch",
        json={"document_ids": [doc2_id, "missing_doc_id"], "queue_name": "processing"},
    )
    assert batch.status_code == 202
    assert batch.json()["submitted"] == 1
    assert batch.json()["rejected"] == 1
    job2_id = [r["job"]["id"] for r in batch.json()["results"] if r["accepted"]][0]

    # Cancel queued job2, then retry it
    cancel = client.post(f"/api/v1/distributed/jobs/{job2_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"
    assert len(fake_queue.revoked) == 1

    retry = client.post(f"/api/v1/distributed/jobs/{job2_id}/retry")
    assert retry.status_code == 202
    assert retry.json()["status"] == "queued"

    # 5. Stale running job recovery
    async def _make_stale() -> None:
        engine = create_async_engine(test_url, echo=False)
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    DistributedJobRecord.__table__.update()
                    .where(DistributedJobRecord.id == job2_id)
                    .values(
                        status="running",
                        last_heartbeat_at=datetime.now(timezone.utc) - timedelta(seconds=600),
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(_make_stale())
    rec = client.post("/api/v1/distributed/jobs/recover-stale")
    assert rec.status_code == 200
    assert job2_id in rec.json()["recovered_job_ids"]

    # 6. Worker health, queue stats, and metrics
    workers_res = client.get("/api/v1/distributed/workers")
    assert workers_res.status_code == 200
    assert any(w["worker_name"] == worker_name and w["is_live"] for w in workers_res.json()["workers"])

    qstats = client.get("/api/v1/distributed/queues/stats")
    assert qstats.status_code == 200
    metrics = client.get("/api/v1/distributed/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["total_completed"] == 1
    assert metrics.json()["total_failed"] == 1

    # 7. Broker interruption handling
    fake_queue.fail_enqueue = True
    broker_err = client.post("/api/v1/distributed/jobs/process", json={"document_id": doc1_id})
    assert broker_err.status_code == 503
    fake_queue.fail_enqueue = False

    # 8. Owner & workspace isolation
    scope["owner"] = f"{prefix}_owner_b"
    scope["workspace"] = f"{prefix}_ws_b"
    assert client.get(f"/api/v1/distributed/jobs/{job1['id']}").status_code == 404
    assert client.post(f"/api/v1/distributed/jobs/{job1['id']}/cancel").status_code == 404
    assert client.post(f"/api/v1/distributed/jobs/{job1['id']}/retry").status_code == 404
