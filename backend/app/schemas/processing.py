from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProcessDocumentRequest(BaseModel):
    """Optional configuration overrides when triggering document processing."""

    chunk_size: int | None = Field(default=None, ge=200, le=8000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=2000)
    min_chunk_size: int | None = Field(default=None, ge=0, le=1000)


class ProcessingRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    workspace_id: str
    owner_id: str
    status: str
    file_format: str | None = None
    processor_version: str
    title: str | None = None
    author: str | None = None
    subject: str | None = None
    language: str | None = None
    source_created_at: str | None = None
    source_modified_at: str | None = None
    page_count: int
    word_count: int
    char_count: int
    paragraph_count: int
    table_count: int
    sheet_count: int
    section_count: int
    chunk_count: int
    ocr_required: bool
    is_empty_content: bool
    warnings_json: list[str] = Field(default_factory=list)
    stats_json: dict[str, Any] = Field(default_factory=dict)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    processing_duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocumentSectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    processing_run_id: str
    document_id: str
    section_order: int
    section_type: str
    heading: str | None = None
    level: int | None = None
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    content_text: str
    structured_json: dict[str, Any] | None = None
    char_count: int
    word_count: int
    created_at: datetime


class DocumentChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    processing_run_id: str
    document_id: str
    chunk_index: int
    chunk_type: str
    heading: str | None = None
    content_text: str
    char_count: int
    word_count: int
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    section_ids_json: list[str] = Field(default_factory=list)
    provenance_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DocumentContentResponse(BaseModel):
    document_id: str
    processing_run_id: str
    status: str
    file_format: str | None = None
    full_text: str
    section_count: int
    word_count: int
    char_count: int
    warnings: list[str] = Field(default_factory=list)


class DocumentStructureResponse(BaseModel):
    document_id: str
    processing_run_id: str
    title: str | None = None
    sections: list[DocumentSectionResponse]
    total_sections: int


class DocumentChunkListResponse(BaseModel):
    document_id: str
    items: list[DocumentChunkResponse]
    total: int
    limit: int
    offset: int


class ProcessingMetadataStatsResponse(BaseModel):
    document_id: str
    latest_run: ProcessingRunResponse | None = None
    total_runs: int
