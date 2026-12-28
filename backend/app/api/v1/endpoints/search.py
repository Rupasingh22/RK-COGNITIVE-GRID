from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.infrastructure.tasks.celery_queue import CeleryTaskQueue
from app.schemas.search import (
    BatchEmbedRequest,
    BatchEmbedResponse,
    EmbeddingJobResponse,
    SearchAnalyticsResponse,
    SearchRequest,
    SearchResponse,
)
from app.services.file_validation_service import FileValidationError
from app.services.search_service import SearchService

router = APIRouter(prefix="/search", tags=["search"])


async def get_search_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> SearchService:
    try:
        return SearchService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
            task_queue=CeleryTaskQueue(),
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


# --- Search ---
@router.post("/keyword", response_model=SearchResponse, summary="Run scoped keyword & phrase search")
async def keyword_search(
    payload: SearchRequest,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchResponse:
    return await service.keyword_search(payload)


@router.post("/semantic", response_model=SearchResponse, summary="Run scoped semantic vector search")
async def semantic_search(
    payload: SearchRequest,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchResponse:
    return await service.semantic_search(payload)


@router.post("/hybrid", response_model=SearchResponse, summary="Run hybrid RRF search with optional KG enrichment")
async def hybrid_search(
    payload: SearchRequest,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchResponse:
    return await service.hybrid_search(payload)


@router.get("/results/{search_id}", response_model=SearchResponse, summary="Retrieve stored search results")
async def get_search_result(
    search_id: str,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchResponse:
    return await service.get_search_result(search_id)


# --- Embeddings ---
@router.post(
    "/embeddings/documents/{document_id}",
    response_model=EmbeddingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Generate embeddings for a document's chunks",
)
async def embed_document(
    document_id: str,
    service: Annotated[SearchService, Depends(get_search_service)],
    rebuild: Annotated[bool, Query()] = False,
    async_mode: Annotated[bool, Query()] = False,
) -> EmbeddingJobResponse:
    return await service.embed_document(document_id, rebuild=rebuild, async_mode=async_mode)


@router.post(
    "/embeddings/batch",
    response_model=BatchEmbedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Generate embeddings for multiple documents",
)
async def embed_batch(
    payload: BatchEmbedRequest,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> BatchEmbedResponse:
    return await service.embed_batch(payload)


@router.get(
    "/embeddings/status/{document_id}",
    summary="Get embedding coverage and latest job status for a document",
)
async def get_embedding_status(
    document_id: str,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> dict[str, Any]:
    return await service.get_embedding_status(document_id)


@router.post(
    "/embeddings/rebuild/{document_id}",
    response_model=EmbeddingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Safely re-embed a document and replace its Qdrant vectors",
)
async def rebuild_document_embeddings(
    document_id: str,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> EmbeddingJobResponse:
    return await service.embed_document(document_id, rebuild=True, async_mode=False)


# --- Vector Management ---
@router.get("/vectors/health", summary="Check Qdrant connectivity")
async def get_vector_health(
    service: Annotated[SearchService, Depends(get_search_service)],
) -> dict[str, Any]:
    return await service.get_vector_health()


@router.get("/vectors/stats", summary="Get primary vector collection statistics")
async def get_vector_stats(
    service: Annotated[SearchService, Depends(get_search_service)],
) -> dict[str, Any]:
    return await service.get_vector_stats()


@router.get("/vectors/collections", summary="List Qdrant collections")
async def list_vector_collections(
    service: Annotated[SearchService, Depends(get_search_service)],
) -> dict[str, Any]:
    return await service.list_vector_collections()


# --- Configuration & Analytics ---
@router.get("/config", summary="Get active search and embedding configuration")
async def get_search_config(
    service: Annotated[SearchService, Depends(get_search_service)],
) -> dict[str, Any]:
    return service.get_config()


@router.get("/models", summary="List supported embedding providers and active model")
async def get_search_models(
    service: Annotated[SearchService, Depends(get_search_service)],
) -> dict[str, Any]:
    return service.get_models()


@router.get("/analytics", response_model=SearchAnalyticsResponse, summary="Get search and embedding analytics")
async def get_search_analytics(
    service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchAnalyticsResponse:
    return await service.get_analytics()
