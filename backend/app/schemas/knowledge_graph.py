from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeGraphJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    workspace_id: str
    owner_id: str
    celery_task_id: str | None = None
    status: str
    stage: str
    neo4j_synced: bool
    entity_count: int
    relationship_count: int
    merged_entity_count: int
    ambiguous_candidates_json: list[dict[str, Any]] = Field(default_factory=list)
    error_message: str | None = None
    execution_duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class KnowledgeGraphJobListResponse(BaseModel):
    items: list[KnowledgeGraphJobResponse]
    total: int
    limit: int
    offset: int


class BatchGraphBuildRequest(BaseModel):
    document_ids: list[str] = Field(..., min_length=1, max_length=50)
    rebuild: bool = False
    async_mode: bool = False


class BatchGraphBuildResponse(BaseModel):
    total_requested: int
    succeeded: int
    failed: int
    jobs: list[KnowledgeGraphJobResponse]


class EntityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    owner_id: str
    canonical_name: str
    normalized_name: str
    entity_type: str
    description: str | None = None
    aliases_json: list[str] = Field(default_factory=list)
    source_doc_ids_json: list[str] = Field(default_factory=list)
    source_chunk_ids_json: list[str] = Field(default_factory=list)
    mention_count: int
    degree: int
    status: str
    merged_into_id: str | None = None
    created_at: datetime
    updated_at: datetime


class EntityListResponse(BaseModel):
    items: list[EntityResponse]
    total: int
    limit: int
    offset: int


class EntityAliasesResponse(BaseModel):
    entity_id: str
    canonical_name: str
    aliases: list[str]


class EntitySourceDocsResponse(BaseModel):
    entity_id: str
    canonical_name: str
    document_ids: list[str]
    chunk_ids: list[str]


class EntityMergeRequest(BaseModel):
    source_entity_id: str
    target_entity_id: str
    reason: str | None = None


class EntityMergeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    owner_id: str
    source_entity_id: str
    target_entity_id: str
    reason: str | None = None
    aliases_moved_json: list[str] = Field(default_factory=list)
    created_at: datetime


class EntityMergeListResponse(BaseModel):
    items: list[EntityMergeResponse]
    total: int


class RelationshipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    owner_id: str
    source_entity_id: str
    target_entity_id: str
    relation_type: str
    confidence: int
    evidence_count: int
    evidence_json: list[dict[str, Any]] = Field(default_factory=list)
    status: str
    created_at: datetime
    updated_at: datetime


class RelationshipListResponse(BaseModel):
    items: list[RelationshipResponse]
    total: int
    limit: int
    offset: int


class RelationshipEvidenceResponse(BaseModel):
    relationship_id: str
    relation_type: str
    source_entity_id: str
    target_entity_id: str
    confidence: int
    evidence: list[dict[str, Any]]


class GraphNodeDTO(BaseModel):
    id: str
    label: str
    entity_type: str
    degree: int = 0
    mention_count: int = 1
    description: str | None = None
    aliases: list[str] = Field(default_factory=list)
    source_doc_ids: list[str] = Field(default_factory=list)


class GraphEdgeDTO(BaseModel):
    id: str
    source: str
    target: str
    relation_type: str
    confidence: int
    evidence_count: int


class SubgraphResponse(BaseModel):
    nodes: list[GraphNodeDTO]
    edges: list[GraphEdgeDTO]
    depth: int = 1
    truncated: bool = False


class TraverseRequest(BaseModel):
    start_entity_id: str
    depth: int = Field(default=2, ge=1, le=4)
    limit: int = Field(default=50, ge=1, le=200)
    relation_types: list[str] | None = None
    min_confidence: int | None = Field(default=None, ge=0, le=100)


class PathResponse(BaseModel):
    found: bool
    source_entity_id: str
    target_entity_id: str
    length: int | None = None
    nodes: list[GraphNodeDTO] = Field(default_factory=list)
    edges: list[GraphEdgeDTO] = Field(default_factory=list)


class GraphOverviewAnalyticsResponse(BaseModel):
    workspace_id: str
    total_entities: int
    total_relationships: int
    isolated_entities: int
    connected_components: int
    total_jobs: int
    jobs_by_status: dict[str, int]
    total_documents: int
    covered_documents: int
    coverage_percent: float
    neo4j_reachable: bool
    most_connected: list[EntityResponse]
    entities_by_type: dict[str, int]
    relationships_by_type: dict[str, int]


class GraphSyncResponse(BaseModel):
    synced: bool
    entities_synced: int
    relationships_synced: int
    reason: str | None = None
