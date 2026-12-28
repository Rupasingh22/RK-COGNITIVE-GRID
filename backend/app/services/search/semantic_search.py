from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.infrastructure.ai.interfaces import EmbeddingProvider
from app.infrastructure.database.models import DocumentChunkRecord, DocumentRecord
from app.infrastructure.database.qdrant_store import QdrantVectorStore
from app.services.search.embedding_provider import (
    EmbeddingProviderError,
    build_embedding_provider,
    get_provider_metadata,
)
from app.services.search.models import ScoreExplanation, SearchFilters, SearchHit
from app.services.search.normalizer import build_excerpt, normalize_query, tokenize_query


class SemanticSearchError(Exception):
    """Raised when semantic search cannot complete (provider or Qdrant unavailable)."""


class SemanticSearchEngine:
    """Embeds queries with the configured provider and searches Qdrant with strict scope isolation."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        provider: EmbeddingProvider | None = None,
        qdrant_store: QdrantVectorStore | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = owner_id
        self._workspace_id = workspace_id
        self._provider = provider or build_embedding_provider(settings)
        self._qdrant = qdrant_store or (
            QdrantVectorStore(
                url=settings.qdrant_url,
                api_key=settings.qdrant_api_key,
                default_collection=settings.qdrant_default_collection,
            )
            if settings.qdrant_configured
            else None
        )

    async def search(
        self,
        query: str,
        *,
        filters: SearchFilters | None = None,
        top_k: int = 10,
        score_threshold: float | None = None,
    ) -> list[SearchHit]:
        clean_query = normalize_query(query, max_chars=self._settings.search_query_max_chars)
        if not clean_query:
            return []
        if self._qdrant is None:
            raise SemanticSearchError("Qdrant vector store is not configured.")

        try:
            vectors = await self._provider.embed_texts([clean_query])
            query_vec = vectors[0]
        except EmbeddingProviderError as exc:
            raise SemanticSearchError(f"Query embedding failed: {exc}") from exc

        meta = get_provider_metadata(self._provider)
        q_filters: dict[str, object] = {"embedding_model": str(meta["model_name"])}
        if filters:
            if filters.document_ids:
                q_filters["document_ids"] = list(filters.document_ids)
            if filters.file_format:
                q_filters["file_format"] = filters.file_format
            if filters.chunk_type:
                q_filters["chunk_type"] = filters.chunk_type
            if filters.source_type:
                q_filters["source_type"] = filters.source_type
            if filters.page_number is not None:
                q_filters["page_number"] = filters.page_number
            if filters.sheet_name:
                q_filters["sheet_name"] = filters.sheet_name

        try:
            raw_hits = await self._qdrant.search_scoped(
                vector=query_vec,
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                limit=top_k,
                score_threshold=score_threshold,
                metadata_filters=q_filters,
                collection_name=self._settings.qdrant_default_collection,
            )
        except Exception as exc:
            raise SemanticSearchError(f"Qdrant search failed: {type(exc).__name__}") from exc

        if not raw_hits:
            return []

        chunk_ids = [str(h["payload"].get("chunk_id") or "") for h in raw_hits if h["payload"].get("chunk_id")]
        stmt = (
            select(DocumentChunkRecord, DocumentRecord.filename, DocumentRecord.file_format)
            .join(DocumentRecord, DocumentRecord.id == DocumentChunkRecord.document_id)
            .where(
                DocumentChunkRecord.id.in_(chunk_ids),
                DocumentChunkRecord.owner_id == self._owner_id,
                DocumentChunkRecord.workspace_id == self._workspace_id,
            )
        )
        rows = {row[0].id: row for row in (await self._session.execute(stmt)).all()}
        terms = tokenize_query(clean_query)

        results: list[SearchHit] = []
        for item in raw_hits:
            cid = str(item["payload"].get("chunk_id") or "")
            hydrated = rows.get(cid)
            if hydrated is None:
                continue
            chunk, filename, file_format = hydrated
            sim_score = float(item["score"])
            results.append(
                SearchHit(
                    document_id=chunk.document_id,
                    chunk_id=chunk.id,
                    document_title=filename,
                    content=chunk.content_text or "",
                    excerpt=build_excerpt(chunk.content_text or "", terms),
                    heading=chunk.heading,
                    chunk_type=chunk.chunk_type,
                    file_format=file_format,
                    page_number=chunk.page_number,
                    sheet_name=chunk.sheet_name,
                    row_start=chunk.row_start,
                    row_end=chunk.row_end,
                    section_ids=list(chunk.section_ids_json or []),
                    score=sim_score,
                    retrieval_sources=["semantic"],
                    explanation=ScoreExplanation(
                        semantic_score=sim_score,
                        sources=["semantic"],
                    ),
                )
            )
        return results
