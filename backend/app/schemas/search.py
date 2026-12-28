from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SearchFiltersSchema(BaseModel):
    document_ids: list[str] | None = None
    file_format: str | None = None
    source_type: str | None = None
    chunk_type: str | None = None
    section_type: str | None = None
    page_number: int | None = None
    sheet_name: str | None = None
    entity_name: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    processing_status: str | None = None
    embedding_status: str | None = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=10, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    score_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    keyword_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    semantic_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    include_entities: bool = True
    filters: SearchFiltersSchema | None = None


class SearchResultItemResponse(BaseModel):
    document_id: str
    chunk_id: str
    document_title: str
    content: str
    excerpt: str
    heading: str | None = None
    chunk_type: str = "text"
    file_format: str | None = None
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    section_ids: list[str] = Field(default_factory=list)
    score: float
    retrieval_sources: list[str] = Field(default_factory=list)
    explanation: dict[str, Any] = Field(default_factory=dict)
    related_entities: list[dict[str, Any]] = Field(default_factory=list)


class SearchResponse(BaseModel):
    search_id: str
    query: str
    search_method: str
    total_results: int
    duration_ms: int
    degraded_fallback: bool = False
    warning: str | None = None
    results: list[SearchResultItemResponse]


class EmbeddingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    workspace_id: str
    owner_id: str
    celery_task_id: str | None = None
    embedding_model: str
    embedding_version: str
    vector_dimensions: int
    collection_name: str
    total_chunks: int
    processed_chunks: int
    skipped_chunks: int
    failed_chunks: int
    progress_percent: int
    attempt_count: int
    status: str
    error_message: str | None = None
    execution_duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class BatchEmbedRequest(BaseModel):
    document_ids: list[str] = Field(..., min_length=1, max_length=50)
    rebuild: bool = False
    async_mode: bool = False


class BatchEmbedResponse(BaseModel):
    total_requested: int
    succeeded: int
    failed: int
    jobs: list[EmbeddingJobResponse]


class SearchAnalyticsResponse(BaseModel):
    workspace_id: str
    total_searches: int
    searches_by_method: dict[str, int]
    avg_duration_ms: float | None = None
    failed_searches: int
    total_chunks: int
    embedded_chunks: int
    embedding_coverage_percent: float
    qdrant_reachable: bool
