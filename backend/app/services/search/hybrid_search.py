from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.repositories.knowledge_graph_repository import KnowledgeGraphRepository
from app.services.search.keyword_search import KeywordSearchEngine
from app.services.search.models import SearchFilters, SearchHit
from app.services.search.ranking import fuse_hybrid_rrf
from app.services.search.semantic_search import SemanticSearchEngine, SemanticSearchError


class HybridSearchEngine:
    """Combines keyword + semantic retrieval using RRF with optional Phase 7 KG enrichment."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        keyword_engine: KeywordSearchEngine | None = None,
        semantic_engine: SemanticSearchEngine | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = owner_id
        self._workspace_id = workspace_id
        self._keyword = keyword_engine or KeywordSearchEngine(
            session, owner_id=owner_id, workspace_id=workspace_id
        )
        self._semantic = semantic_engine or SemanticSearchEngine(
            session=session,
            settings=settings,
            owner_id=owner_id,
            workspace_id=workspace_id,
        )
        self._kg = KnowledgeGraphRepository(session, owner_id=owner_id, workspace_id=workspace_id)

    async def _apply_entity_filter(self, filters: SearchFilters) -> SearchFilters:
        if not filters.entity_name:
            return filters
        matches = await self._kg.list_active_entities(query=filters.entity_name, limit=25)
        doc_ids: set[str] = set()
        for ent in matches:
            doc_ids.update(ent.source_doc_ids_json or [])
        if filters.document_ids:
            doc_ids &= set(filters.document_ids)
        return SearchFilters(
            document_ids=list(doc_ids) if doc_ids else ["__no_matching_entity_docs__"],
            file_format=filters.file_format,
            source_type=filters.source_type,
            chunk_type=filters.chunk_type,
            section_type=filters.section_type,
            page_number=filters.page_number,
            sheet_name=filters.sheet_name,
            entity_name=filters.entity_name,
            date_from=filters.date_from,
            date_to=filters.date_to,
            processing_status=filters.processing_status,
            embedding_status=filters.embedding_status,
        )

    async def enrich_with_entities(self, hits: list[SearchHit]) -> list[SearchHit]:
        if not hits:
            return hits
        try:
            entities = await self._kg.list_active_entities(limit=500)
            by_doc: dict[str, list[dict]] = {}
            for ent in entities:
                info = {
                    "entity_id": ent.id,
                    "canonical_name": ent.canonical_name,
                    "entity_type": ent.entity_type,
                }
                for did in ent.source_doc_ids_json or []:
                    by_doc.setdefault(did, []).append(info)
            for hit in hits:
                hit.related_entities = by_doc.get(hit.document_id, [])[:8]
        except Exception:
            # Never fail search if optional KG enrichment encounters an issue
            pass
        return hits

    async def search(
        self,
        query: str,
        *,
        filters: SearchFilters | None = None,
        top_k: int = 10,
        score_threshold: float | None = None,
        keyword_weight: float | None = None,
        semantic_weight: float | None = None,
        include_entities: bool = True,
    ) -> tuple[list[SearchHit], bool, str | None]:
        """Return (hits, degraded_fallback, warning_message)."""
        active_filters = await self._apply_entity_filter(filters) if filters else None
        candidate_k = min(100, max(top_k * 3, 20))

        keyword_hits = await self._keyword.search(
            query,
            filters=active_filters,
            top_k=candidate_k,
        )

        degraded_fallback = False
        warning: str | None = None
        semantic_hits: list[SearchHit] = []
        try:
            semantic_hits = await self._semantic.search(
                query,
                filters=active_filters,
                top_k=candidate_k,
                score_threshold=score_threshold,
            )
        except SemanticSearchError as exc:
            degraded_fallback = True
            warning = f"Semantic search unavailable; fell back to keyword retrieval ({exc})."

        if degraded_fallback:
            results = keyword_hits[:top_k]
        else:
            results = fuse_hybrid_rrf(
                keyword_hits=keyword_hits,
                semantic_hits=semantic_hits,
                rrf_k=self._settings.search_rrf_k,
                keyword_weight=keyword_weight
                if keyword_weight is not None
                else self._settings.search_keyword_weight,
                semantic_weight=semantic_weight
                if semantic_weight is not None
                else self._settings.search_semantic_weight,
                top_k=top_k,
            )

        if include_entities:
            results = await self.enrich_with_entities(results)

        return results, degraded_fallback, warning
