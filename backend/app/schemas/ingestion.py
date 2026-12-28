from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DataSourceType = Literal[
    "file_upload",
    "api",
    "repository",
    "database",
    "object_storage",
]

IngestionJobStatus = Literal[
    "pending",
    "processing",
    "completed",
    "failed",
]


class DataSourceCreate(BaseModel):
    """Request body for registering a new data source."""

    name: str = Field(..., min_length=1, max_length=200)
    source_type: DataSourceType = "file_upload"
    description: str | None = Field(default=None, max_length=1000)
    config: dict[str, Any] = Field(
        default_factory=dict,
        description="Non-secret connector metadata for future integrations.",
    )


class DataSourceResponse(BaseModel):
    """Serialized registered data source."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    owner_id: str
    name: str
    source_type: str
    description: str | None = None
    config_json: dict[str, Any] = Field(default_factory=dict)
    status: str
    created_at: datetime
    updated_at: datetime


class DataSourceListResponse(BaseModel):
    items: list[DataSourceResponse]
    total: int


class DocumentResponse(BaseModel):
    """Serialized document metadata without exposing absolute filesystem paths."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    owner_id: str
    source_id: str | None = None
    filename: str
    file_format: str | None = None
    content_type: str
    size_bytes: int
    checksum_sha256: str
    status: str
    latest_job_id: str | None = None
    metadata_json: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class IngestionJobResponse(BaseModel):
    """Serialized ingestion job lifecycle record."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    owner_id: str
    document_id: str | None = None
    source_id: str | None = None
    original_filename: str | None = None
    status: str
    stage: str
    is_duplicate: bool
    attempt_count: int
    max_attempts: int
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class IngestionJobListResponse(BaseModel):
    items: list[IngestionJobResponse]
    total: int
    limit: int
    offset: int


class IngestionUploadResult(BaseModel):
    """Outcome of ingesting a single file."""

    accepted: bool
    is_duplicate: bool = False
    message: str
    job: IngestionJobResponse
    document: DocumentResponse | None = None
    error_code: str | None = None
    error_message: str | None = None


class BatchIngestionUploadResponse(BaseModel):
    """Outcome of ingesting multiple files in one request."""

    total_files: int
    succeeded: int
    duplicates: int
    failed: int
    results: list[IngestionUploadResult]


class IngestionRetryResponse(BaseModel):
    job: IngestionJobResponse
    document: DocumentResponse | None = None
    message: str


class IngestionStatsResponse(BaseModel):
    workspace_id: str
    total_documents: int
    total_sources: int
    total_size_bytes: int
    documents_by_format: dict[str, int]
    documents_by_status: dict[str, int]
    jobs_by_status: dict[str, int]
    duplicate_jobs: int
    supported_formats: list[str]
    max_upload_size_bytes: int
    max_batch_upload_files: int
