from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MultimodalJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    workspace_id: str
    owner_id: str
    celery_task_id: str | None = None
    media_type: str
    status: str
    stage: str
    progress_percent: int
    attempt_count: int
    cancel_requested: bool
    provider_summary_json: dict[str, Any] = Field(default_factory=dict)
    warnings_json: list[str] = Field(default_factory=list)
    error_message: str | None = None
    execution_duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class MultimodalContentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    media_type: str
    content_type: str
    extracted_text: str | None = None
    structured_content_json: dict[str, Any] | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    page_number: int | None = None
    sheet_name: str | None = None
    timestamp_start_ms: int | None = None
    timestamp_end_ms: int | None = None
    frame_number: int | None = None
    source_reference: str | None = None
    provider_name: str
    provider_version: str
    extraction_status: str
    error_details: str | None = None
    created_at: datetime


class MultimodalAssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    asset_type: str
    content_type: str
    size_bytes: int
    sha256_hash: str | None = None
    timestamp_ms: int | None = None
    frame_number: int | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class MultimodalSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    segment_order: int
    segment_type: str
    text_content: str | None = None
    speaker_label: str | None = None
    language: str | None = None
    page_number: int | None = None
    timestamp_start_ms: int | None = None
    timestamp_end_ms: int | None = None
    frame_number: int | None = None
    asset_id: str | None = None
    provider_name: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
