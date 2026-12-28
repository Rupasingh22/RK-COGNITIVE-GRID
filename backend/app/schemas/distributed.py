from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DistributedQueueName = Literal["default", "ingestion", "processing", "priority"]
DistributedJobStatus = Literal[
    "queued",
    "pending",
    "running",
    "completed",
    "failed",
    "retrying",
    "cancelled",
]


class SubmitDistributedProcessRequest(BaseModel):
    document_id: str = Field(..., min_length=1, max_length=64)
    queue_name: DistributedQueueName = "processing"
    priority: int = Field(default=5, ge=0, le=9)
    chunk_size: int | None = Field(default=None, ge=200, le=8000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=2000)
    min_chunk_size: int | None = Field(default=None, ge=0, le=1000)


class SubmitBatchDistributedProcessRequest(BaseModel):
    document_ids: list[str] = Field(..., min_length=1, max_length=50)
    queue_name: DistributedQueueName = "processing"
    priority: int = Field(default=5, ge=0, le=9)
    chunk_size: int | None = Field(default=None, ge=200, le=8000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=2000)
    min_chunk_size: int | None = Field(default=None, ge=0, le=1000)


class DistributedJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    celery_task_id: str | None = None
    document_id: str | None = None
    workspace_id: str
    owner_id: str
    task_type: str
    queue_name: str
    priority: int
    status: str
    stage: str
    progress_percent: int
    attempt_count: int
    max_attempts: int
    next_retry_at: datetime | None = None
    cancel_requested: bool
    worker_name: str | None = None
    last_heartbeat_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    execution_duration_ms: int | None = None
    error_category: str | None = None
    error_message: str | None = None
    result_summary_json: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class DistributedJobAttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_id: str
    attempt_number: int
    celery_task_id: str | None = None
    worker_name: str | None = None
    status: str
    error_category: str | None = None
    error_message: str | None = None
    execution_duration_ms: int | None = None
    started_at: datetime
    completed_at: datetime | None = None


class DistributedJobListResponse(BaseModel):
    items: list[DistributedJobResponse]
    total: int
    limit: int
    offset: int


class DistributedJobAttemptListResponse(BaseModel):
    job_id: str
    items: list[DistributedJobAttemptResponse]


class BatchSubmitItemResult(BaseModel):
    document_id: str
    accepted: bool
    deduplicated: bool = False
    message: str
    job: DistributedJobResponse | None = None


class BatchDistributedSubmitResponse(BaseModel):
    total_requested: int
    submitted: int
    deduplicated: int
    rejected: int
    results: list[BatchSubmitItemResult]


class WorkerStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    worker_name: str
    status: str
    queues_json: list[str] = Field(default_factory=list)
    concurrency: int
    active_tasks: int
    completed_tasks: int
    failed_tasks: int
    last_heartbeat_at: datetime
    is_live: bool = False


class WorkersHealthResponse(BaseModel):
    total_workers: int
    active_workers: int
    available_workers: int
    broker_reachable: bool
    workers: list[WorkerStatusResponse]


class QueueStatsResponse(BaseModel):
    queues: dict[str, dict[str, int]]
    total_queued: int
    total_running: int
    total_retrying: int


class DistributedMetricsResponse(BaseModel):
    workspace_id: str
    total_jobs: int
    jobs_by_status: dict[str, int]
    total_completed: int
    total_failed: int
    total_retried_jobs: int
    avg_execution_duration_ms: float | None = None
    avg_queue_wait_ms: float | None = None
    active_workers: int
    total_workers: int


class StaleJobRecoveryResponse(BaseModel):
    recovered_count: int
    recovered_job_ids: list[str]
