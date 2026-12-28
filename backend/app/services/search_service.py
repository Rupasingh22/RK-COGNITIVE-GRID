import time
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, NotFoundException
from app.infrastructure.database.models import EmbeddingJobRecord, SearchEventRecord
from app.infrastructure.database.qdrant_store import QdrantVectorStore
from app.infrastructure.tasks.celery_queue import CeleryTaskQueue
from app.repositories.document_repository import DocumentRepository
from app.repositories.search_repository import SearchRepository
from app.schemas.search import (
    BatchEmbedRequest,
    BatchEmbedResponse,
    EmbeddingJobResponse,
    SearchAnalyticsResponse,
    SearchFiltersSchema,
    SearchRequest,
    SearchResponse,
    SearchResultItemResponse,
)
from app.services.file_validation_service import validate_scope_identifier
from app.services.search.embedding_provider import (
    build_embedding_provider,
    get_provider_metadata,
)
from app.services.search.embedding_service import EmbeddingGenerationService
from app.services.search.hybrid_search import HybridSearchEngine
from app.services.search.keyword_search import KeywordSearchEngine
from app.services.search.models import SearchFilters
from app.services.search.semantic_search import SemanticSearchEngine, SemanticSearchError


def _to_filters(schema: SearchFiltersSchema | None) -> SearchFilters | None:
    if schema is None:
        return None
    return SearchFilters(**schema.model_dump())


class SearchService:
    """High-level Phase 8 Semantic & Hybrid Search orchestration service."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        qdrant_store: QdrantVectorStore | None = None,
        task_queue: CeleryTaskQueue | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._qdrant = qdrant_store or (
            QdrantVectorStore(
                url=settings.qdrant_url,
                api_key=settings.qdrant_api_key,
                default_collection=settings.qdrant_default_collection,
            )
            if settings.qdrant_configured
            else None
        )
        self._queue = task_queue
        self._repo = SearchRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._docs = DocumentRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)

    async def _record_search_event(
        self,
        *,
        query: str,
        method: str,
        results: list[dict[str, Any]],
        duration_ms: int,
        filters: SearchFilters | None,
        degraded: bool = False,
        status: str = "ok",
        error_message: str | None = None,
    ) -> str:
        sid = f"srch_{uuid4().hex}"
        event = SearchEventRecord(
            id=sid,
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            query_text=query[:1024],
            search_method=method,
            result_count=len(results),
            duration_ms=duration_ms,
            degraded_fallback=degraded,
            status=status,
            error_message=error_message,
            results_json=results[:25],
            filters_json=filters.to_dict() if filters else {},
        )
        await self._repo.add_search_event(event)
        await self._session.commit()
        return sid

    async def keyword_search(self, payload: SearchRequest) -> SearchResponse:
        t0 = time.monotonic()
        filters = _to_filters(payload.filters)
        engine = KeywordSearchEngine(
            self._session, owner_id=self._owner_id, workspace_id=self._workspace_id
        )
        hits = await engine.search(
            payload.query,
            filters=filters,
            top_k=payload.top_k,
            offset=payload.offset,
        )
        duration_ms = int((time.monotonic() - t0) * 1000)
        raw = [h.to_dict() for h in hits]
        sid = await self._record_search_event(
            query=payload.query,
            method="keyword",
            results=raw,
            duration_ms=duration_ms,
            filters=filters,
        )
        return SearchResponse(
            search_id=sid,
            query=payload.query,
            search_method="keyword",
            total_results=len(raw),
            duration_ms=duration_ms,
            results=[SearchResultItemResponse(**item) for item in raw],
        )

    async def semantic_search(self, payload: SearchRequest) -> SearchResponse:
        t0 = time.monotonic()
        filters = _to_filters(payload.filters)
        engine = SemanticSearchEngine(
            session=self._session,
            settings=self._settings,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            qdrant_store=self._qdrant,
        )
        try:
            hits = await engine.search(
                payload.query,
                filters=filters,
                top_k=payload.top_k,
                score_threshold=payload.score_threshold,
            )
        except SemanticSearchError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            await self._record_search_event(
                query=payload.query,
                method="semantic",
                results=[],
                duration_ms=duration_ms,
                filters=filters,
                status="failed",
                error_message=str(exc),
            )
            raise AppException(message=str(exc), code="SEMANTIC_SEARCH_UNAVAILABLE", status_code=503) from exc

        duration_ms = int((time.monotonic() - t0) * 1000)
        raw = [h.to_dict() for h in hits]
        sid = await self._record_search_event(
            query=payload.query,
            method="semantic",
            results=raw,
            duration_ms=duration_ms,
            filters=filters,
        )
        return SearchResponse(
            search_id=sid,
            query=payload.query,
            search_method="semantic",
            total_results=len(raw),
            duration_ms=duration_ms,
            results=[SearchResultItemResponse(**item) for item in raw],
        )

    async def hybrid_search(self, payload: SearchRequest) -> SearchResponse:
        t0 = time.monotonic()
        filters = _to_filters(payload.filters)
        semantic_engine = SemanticSearchEngine(
            session=self._session,
            settings=self._settings,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            qdrant_store=self._qdrant,
        )
        engine = HybridSearchEngine(
            session=self._session,
            settings=self._settings,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            semantic_engine=semantic_engine,
        )
        hits, degraded, warning = await engine.search(
            payload.query,
            filters=filters,
            top_k=payload.top_k,
            score_threshold=payload.score_threshold,
            keyword_weight=payload.keyword_weight,
            semantic_weight=payload.semantic_weight,
            include_entities=payload.include_entities,
        )
        duration_ms = int((time.monotonic() - t0) * 1000)
        raw = [h.to_dict() for h in hits]
        sid = await self._record_search_event(
            query=payload.query,
            method="hybrid",
            results=raw,
            duration_ms=duration_ms,
            filters=filters,
            degraded=degraded,
            error_message=warning,
        )
        return SearchResponse(
            search_id=sid,
            query=payload.query,
            search_method="hybrid",
            total_results=len(raw),
            duration_ms=duration_ms,
            degraded_fallback=degraded,
            warning=warning,
            results=[SearchResultItemResponse(**item) for item in raw],
        )

    async def get_search_result(self, search_id: str) -> SearchResponse:
        event = await self._repo.get_search_event(search_id)
        if event is None:
            raise NotFoundException(f"Search result '{search_id}' not found.")
        return SearchResponse(
            search_id=event.id,
            query=event.query_text,
            search_method=event.search_method,
            total_results=event.result_count,
            duration_ms=event.duration_ms,
            degraded_fallback=event.degraded_fallback,
            warning=event.error_message,
            results=[SearchResultItemResponse(**r) for r in (event.results_json or [])],
        )

    # --- Embeddings ---
    async def embed_document(
        self,
        document_id: str,
        *,
        rebuild: bool = False,
        async_mode: bool = False,
    ) -> EmbeddingJobResponse:
        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")

        provider = build_embedding_provider(self._settings)
        meta = get_provider_metadata(provider)

        if async_mode and self._queue is not None:
            job = EmbeddingJobRecord(
                id=f"embjob_{uuid4().hex}",
                document_id=document_id,
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                embedding_model=str(meta["model_name"]),
                embedding_version=str(meta["version"]),
                vector_dimensions=int(meta["dimensions"]),
                collection_name=self._settings.qdrant_default_collection,
                status="queued",
            )
            await self._repo.add_embedding_job(job)
            await self._session.commit()
            dispatch = await self._queue.enqueue(
                "rk_grid.tasks.embed_document",
                {
                    "job_id": job.id,
                    "document_id": document_id,
                    "owner_id": self._owner_id,
                    "workspace_id": self._workspace_id,
                    "rebuild": rebuild,
                },
                queue="processing",
                priority=5,
            )
            job.celery_task_id = dispatch.task_id
            await self._session.commit()
            await self._session.refresh(job)
            return EmbeddingJobResponse.model_validate(job)

        service = EmbeddingGenerationService(
            session=self._session,
            settings=self._settings,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            provider=provider,
            qdrant_store=self._qdrant,
        )
        job = await service.embed_document(document_id, rebuild=rebuild)
        return EmbeddingJobResponse.model_validate(job)

    async def embed_batch(self, payload: BatchEmbedRequest) -> BatchEmbedResponse:
        jobs: list[EmbeddingJobResponse] = []
        succeeded = 0
        failed = 0
        for doc_id in payload.document_ids:
            try:
                job = await self.embed_document(
                    doc_id,
                    rebuild=payload.rebuild,
                    async_mode=payload.async_mode,
                )
                jobs.append(job)
                if job.status in {"completed", "completed_partial", "queued"}:
                    succeeded += 1
                else:
                    failed += 1
            except (NotFoundException, AppException):
                failed += 1
        return BatchEmbedResponse(
            total_requested=len(payload.document_ids),
            succeeded=succeeded,
            failed=failed,
            jobs=jobs,
        )

    async def get_embedding_status(self, document_id: str) -> dict[str, Any]:
        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        latest = await self._repo.get_latest_embedding_job(document_id)
        metas = await self._repo.list_chunk_embedding_meta(document_id)
        return {
            "document_id": document_id,
            "embedded_chunks": len(metas),
            "synced_chunks": sum(1 for m in metas if m.synced_to_qdrant),
            "latest_job": EmbeddingJobResponse.model_validate(latest).model_dump() if latest else None,
        }

    # --- Vectors & Config & Analytics ---
    async def get_vector_health(self) -> dict[str, Any]:
        ok = False
        if self._qdrant is not None:
            ok = await self._qdrant.ping()
        return {"qdrant_configured": self._settings.qdrant_configured, "reachable": ok}

    async def get_vector_stats(self) -> dict[str, Any]:
        if self._qdrant is None:
            return {"reachable": False, "collection": None}
        try:
            stats = await self._qdrant.get_collection_stats(self._settings.qdrant_default_collection)
            return {"reachable": True, "collection": stats}
        except Exception as exc:
            return {"reachable": False, "error": type(exc).__name__, "collection": None}

    async def list_vector_collections(self) -> dict[str, Any]:
        if self._qdrant is None:
            return {"collections": []}
        try:
            cols = await self._qdrant.list_collections()
            return {"collections": cols}
        except Exception as exc:
            return {"collections": [], "error": type(exc).__name__}

    def get_config(self) -> dict[str, Any]:
        provider = build_embedding_provider(self._settings)
        return {
            "embedding_provider": self._settings.embedding_provider,
            "embedding": get_provider_metadata(provider),
            "default_collection": self._settings.qdrant_default_collection,
            "default_top_k": self._settings.search_default_top_k,
            "rrf_k": self._settings.search_rrf_k,
            "semantic_weight": self._settings.search_semantic_weight,
            "keyword_weight": self._settings.search_keyword_weight,
            "batch_size": self._settings.embedding_batch_size,
        }

    def get_models(self) -> dict[str, Any]:
        return {
            "active_model": self._settings.embedding_model_name,
            "active_provider": self._settings.embedding_provider,
            "dimensions": self._settings.embedding_dimensions,
            "available_providers": [
                {"id": "local_hash", "label": "Local Deterministic Hash (Offline)", "requires_api_key": False},
                {"id": "sentence_transformers", "label": "Sentence Transformers (Local)", "requires_api_key": False},
                {"id": "none", "label": "Disabled", "requires_api_key": False},
            ],
        }

    async def get_analytics(self) -> SearchAnalyticsResponse:
        by_method = await self._repo.count_searches_by_method()
        avg_ms = await self._repo.avg_search_duration_ms()
        failed = await self._repo.count_failed_searches()
        total_chunks = await self._repo.count_total_chunks()
        embedded = await self._repo.count_embedded_chunks(synced_only=False)
        coverage = round((embedded / total_chunks) * 100.0, 1) if total_chunks > 0 else 0.0
        q_ok = False
        if self._qdrant is not None:
            try:
                q_ok = await self._qdrant.ping()
            except Exception:
                q_ok = False
        return SearchAnalyticsResponse(
            workspace_id=self._workspace_id,
            total_searches=sum(by_method.values()),
            searches_by_method=by_method,
            avg_duration_ms=avg_ms,
            failed_searches=failed,
            total_chunks=total_chunks,
            embedded_chunks=embedded,
            embedding_coverage_percent=coverage,
            qdrant_reachable=q_ok,
        )
