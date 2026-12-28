from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RagAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1500)
    conversation_id: str | None = None
    retrieval_strategy: str = Field(default="hybrid", pattern="^(hybrid|semantic|keyword)$")
    top_k: int = Field(default=10, ge=1, le=50)
    include_graph_expansion: bool = True
    file_format: str | None = None
    entity_name: str | None = None
    document_ids: list[str] | None = None


class RagAskResponse(BaseModel):
    execution_id: str
    conversation_id: str | None = None
    question: str
    answer: str
    answer_status: str
    evidence_strength: str
    retrieval_strategy: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    supporting_documents: list[str] = Field(default_factory=list)
    supporting_chunks: list[str] = Field(default_factory=list)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    execution_statistics: dict[str, Any] = Field(default_factory=dict)


class RagFeedbackRequest(BaseModel):
    execution_id: str
    rating: int = Field(..., ge=1, le=5)
    note: str | None = Field(default=None, max_length=1000)


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=256)


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    owner_id: str
    title: str
    summary: str | None = None
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int


class RagMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    role: str
    content: str
    execution_id: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class RagExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str | None = None
    question: str
    answer: str
    answer_status: str
    evidence_strength: str
    retrieval_strategy: str
    llm_provider: str
    llm_model: str
    prompt_version: str
    retrieved_doc_ids_json: list[str] = Field(default_factory=list)
    retrieved_chunk_ids_json: list[str] = Field(default_factory=list)
    citations_json: list[dict[str, Any]] = Field(default_factory=list)
    retrieval_details_json: dict[str, Any] = Field(default_factory=dict)
    warnings_json: list[str] = Field(default_factory=list)
    conflicts_json: list[dict[str, Any]] = Field(default_factory=list)
    candidate_count: int
    selected_context_count: int
    citation_count: int
    context_tokens_est: int
    generation_tokens_est: int
    retrieval_duration_ms: int
    reranking_duration_ms: int
    generation_duration_ms: int
    total_duration_ms: int
    feedback_rating: int | None = None
    created_at: datetime
