from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.infrastructure.tasks.celery_queue import CeleryTaskQueue
from app.schemas.knowledge_graph import (
    BatchGraphBuildRequest,
    BatchGraphBuildResponse,
    EntityAliasesResponse,
    EntityListResponse,
    EntityMergeListResponse,
    EntityMergeRequest,
    EntityMergeResponse,
    EntityResponse,
    EntitySourceDocsResponse,
    GraphOverviewAnalyticsResponse,
    GraphSyncResponse,
    KnowledgeGraphJobListResponse,
    KnowledgeGraphJobResponse,
    PathResponse,
    RelationshipEvidenceResponse,
    RelationshipListResponse,
    RelationshipResponse,
    SubgraphResponse,
    TraverseRequest,
)
from app.services.file_validation_service import FileValidationError
from app.services.knowledge_graph_service import KnowledgeGraphService

router = APIRouter(prefix="/knowledge-graph", tags=["knowledge-graph"])


async def get_kg_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> KnowledgeGraphService:
    try:
        return KnowledgeGraphService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
            task_queue=CeleryTaskQueue(),
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


# --- Graph Construction ---
@router.post(
    "/build/{document_id}",
    response_model=KnowledgeGraphJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Build knowledge graph for a processed document",
)
async def build_document_graph(
    document_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    rebuild: Annotated[bool, Query()] = False,
    async_mode: Annotated[bool, Query()] = False,
) -> KnowledgeGraphJobResponse:
    return await service.build_document_graph(document_id, rebuild=rebuild, async_mode=async_mode)


@router.post(
    "/build/batch",
    response_model=BatchGraphBuildResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Build knowledge graphs for multiple documents",
)
async def build_batch_graphs(
    payload: BatchGraphBuildRequest,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> BatchGraphBuildResponse:
    return await service.build_batch_graphs(payload)


@router.post(
    "/rebuild/{document_id}",
    response_model=KnowledgeGraphJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Safely rebuild knowledge graph for a document",
)
async def rebuild_document_graph(
    document_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> KnowledgeGraphJobResponse:
    return await service.build_document_graph(document_id, rebuild=True, async_mode=False)


@router.get(
    "/jobs",
    response_model=KnowledgeGraphJobListResponse,
    summary="List knowledge graph construction jobs",
)
async def list_kg_jobs(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    job_status: Annotated[str | None, Query(alias="status")] = None,
    document_id: Annotated[str | None, Query()] = None,
) -> KnowledgeGraphJobListResponse:
    return await service.list_jobs(
        limit=limit,
        offset=offset,
        status=job_status,
        document_id=document_id,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=KnowledgeGraphJobResponse,
    summary="Get knowledge graph build job status",
)
async def get_kg_job(
    job_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> KnowledgeGraphJobResponse:
    return await service.get_job(job_id)


@router.post(
    "/jobs/{job_id}/retry",
    response_model=KnowledgeGraphJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed or unsynced knowledge graph build job",
)
async def retry_kg_job(
    job_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> KnowledgeGraphJobResponse:
    return await service.retry_job(job_id)


@router.post(
    "/sync/reconcile",
    response_model=GraphSyncResponse,
    summary="Reconcile PostgreSQL knowledge graph metadata into Neo4j",
)
async def reconcile_neo4j(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> GraphSyncResponse:
    return await service.reconcile_neo4j()


# --- Entities ---
@router.get(
    "/entities",
    response_model=EntityListResponse,
    summary="List canonical entities in the workspace",
)
async def list_entities(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    entity_type: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
) -> EntityListResponse:
    return await service.list_entities(limit=limit, offset=offset, entity_type=entity_type, query=q)


@router.get(
    "/entities/search",
    response_model=EntityListResponse,
    summary="Search entities by name",
)
async def search_entities(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    q: Annotated[str, Query(min_length=1, max_length=128)],
    entity_type: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> EntityListResponse:
    return await service.list_entities(limit=limit, offset=0, entity_type=entity_type, query=q)


@router.get(
    "/entities/ambiguous",
    summary="List ambiguous entity match candidates awaiting review",
)
async def list_ambiguous_entities(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> dict[str, Any]:
    items = await service.list_ambiguous_candidates()
    return {"items": items, "total": len(items)}


@router.post(
    "/entities/merge",
    response_model=EntityMergeResponse,
    summary="Perform a controlled merge of two entities",
)
async def merge_entities(
    payload: EntityMergeRequest,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> EntityMergeResponse:
    return await service.merge_entities(payload)


@router.get(
    "/merges",
    response_model=EntityMergeListResponse,
    summary="List entity merge audit history",
)
async def list_merges(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EntityMergeListResponse:
    return await service.list_merges(limit=limit, offset=offset)


@router.get(
    "/entities/{entity_id}",
    response_model=EntityResponse,
    summary="Retrieve entity details",
)
async def get_entity(
    entity_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> EntityResponse:
    return await service.get_entity(entity_id)


@router.get(
    "/entities/{entity_id}/aliases",
    response_model=EntityAliasesResponse,
    summary="Retrieve entity aliases",
)
async def get_entity_aliases(
    entity_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> EntityAliasesResponse:
    return await service.get_entity_aliases(entity_id)


@router.get(
    "/entities/{entity_id}/documents",
    response_model=EntitySourceDocsResponse,
    summary="Retrieve entity source documents and chunks",
)
async def get_entity_documents(
    entity_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> EntitySourceDocsResponse:
    return await service.get_entity_documents(entity_id)


@router.get(
    "/entities/{entity_id}/neighbors",
    response_model=SubgraphResponse,
    summary="Retrieve entity neighbors subgraph",
)
async def get_entity_neighbors(
    entity_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    depth: Annotated[int, Query(ge=1, le=4)] = 1,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> SubgraphResponse:
    return await service.get_neighbors(entity_id, depth=depth, limit=limit)


# --- Relationships ---
@router.get(
    "/relationships",
    response_model=RelationshipListResponse,
    summary="List relationships with optional type, entity, and confidence filters",
)
async def list_relationships(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    relation_type: Annotated[str | None, Query()] = None,
    entity_id: Annotated[str | None, Query()] = None,
    min_confidence: Annotated[int | None, Query(ge=0, le=100)] = None,
) -> RelationshipListResponse:
    return await service.list_relationships(
        limit=limit,
        offset=offset,
        relation_type=relation_type,
        entity_id=entity_id,
        min_confidence=min_confidence,
    )


@router.get(
    "/relationships/{relationship_id}",
    response_model=RelationshipResponse,
    summary="Retrieve relationship details",
)
async def get_relationship(
    relationship_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> RelationshipResponse:
    return await service.get_relationship(relationship_id)


@router.get(
    "/relationships/{relationship_id}/evidence",
    response_model=RelationshipEvidenceResponse,
    summary="Retrieve supporting provenance evidence for a relationship",
)
async def get_relationship_evidence(
    relationship_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> RelationshipEvidenceResponse:
    return await service.get_relationship_evidence(relationship_id)


# --- Exploration ---
@router.post(
    "/traverse",
    response_model=SubgraphResponse,
    summary="Perform bounded multi-hop graph traversal",
)
async def traverse_graph(
    payload: TraverseRequest,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> SubgraphResponse:
    return await service.traverse(payload)


@router.get(
    "/paths",
    response_model=PathResponse,
    summary="Find shortest path between two entities",
)
async def find_path(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    source_entity_id: Annotated[str, Query()],
    target_entity_id: Annotated[str, Query()],
    max_depth: Annotated[int, Query(ge=1, le=6)] = 4,
) -> PathResponse:
    return await service.find_path(
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        max_depth=max_depth,
    )


@router.get(
    "/documents/{document_id}/graph",
    response_model=SubgraphResponse,
    summary="Retrieve subgraph extracted from a document",
)
async def get_document_graph(
    document_id: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> SubgraphResponse:
    return await service.get_document_graph(document_id)


@router.get(
    "/topics/{topic}/graph",
    response_model=SubgraphResponse,
    summary="Retrieve subgraph centered on a topic",
)
async def get_topic_graph(
    topic: str,
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> SubgraphResponse:
    return await service.get_topic_graph(topic, limit=limit)


# --- Analytics ---
@router.get(
    "/analytics/overview",
    response_model=GraphOverviewAnalyticsResponse,
    summary="Get knowledge graph overview analytics",
)
async def get_analytics_overview(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> GraphOverviewAnalyticsResponse:
    return await service.get_overview_analytics()


@router.get(
    "/analytics/entities",
    summary="Get entity distribution statistics",
)
async def get_entity_analytics(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> dict[str, Any]:
    overview = await service.get_overview_analytics()
    return {
        "total_entities": overview.total_entities,
        "isolated_entities": overview.isolated_entities,
        "entities_by_type": overview.entities_by_type,
        "most_connected": overview.most_connected,
    }


@router.get(
    "/analytics/relationships",
    summary="Get relationship distribution statistics",
)
async def get_relationship_analytics(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> dict[str, Any]:
    overview = await service.get_overview_analytics()
    return {
        "total_relationships": overview.total_relationships,
        "relationships_by_type": overview.relationships_by_type,
        "connected_components": overview.connected_components,
    }


@router.get(
    "/analytics/coverage",
    summary="Get document graph coverage statistics",
)
async def get_coverage_analytics(
    service: Annotated[KnowledgeGraphService, Depends(get_kg_service)],
) -> dict[str, Any]:
    overview = await service.get_overview_analytics()
    return {
        "total_documents": overview.total_documents,
        "covered_documents": overview.covered_documents,
        "coverage_percent": overview.coverage_percent,
        "neo4j_reachable": overview.neo4j_reachable,
    }
