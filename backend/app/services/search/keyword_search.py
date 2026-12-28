from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import DocumentChunkRecord, DocumentRecord
from app.services.search.models import ScoreExplanation, SearchFilters, SearchHit
from app.services.search.normalizer import (
    build_excerpt,
    compute_lexical_score,
    extract_phrases,
    normalize_query,
    tokenize_query,
)


class KeywordSearchEngine:
    """Owner/workspace-isolated keyword & phrase search over PostgreSQL chunks."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    async def search(
        self,
        query: str,
        *,
        filters: SearchFilters | None = None,
        top_k: int = 10,
        offset: int = 0,
    ) -> list[SearchHit]:
        clean_query = normalize_query(query)
        if not clean_query:
            return []
        terms = tokenize_query(clean_query)
        phrases = extract_phrases(clean_query)
        if not terms and not phrases:
            return []

        stmt = (
            select(DocumentChunkRecord, DocumentRecord.filename, DocumentRecord.file_format)
            .join(DocumentRecord, DocumentRecord.id == DocumentChunkRecord.document_id)
            .where(
                DocumentChunkRecord.owner_id == self._owner_id,
                DocumentChunkRecord.workspace_id == self._workspace_id,
                DocumentRecord.owner_id == self._owner_id,
                DocumentRecord.workspace_id == self._workspace_id,
            )
        )

        # Lexical filter pushdown (safe parameterized LIKE patterns)
        like_clauses = []
        for term in terms[:8]:
            pat = f"%{term}%"
            like_clauses.append(DocumentChunkRecord.content_text.ilike(pat))
            like_clauses.append(DocumentChunkRecord.heading.ilike(pat))
            like_clauses.append(DocumentRecord.filename.ilike(pat))
        for phrase in phrases[:4]:
            pat = f"%{phrase}%"
            like_clauses.append(DocumentChunkRecord.content_text.ilike(pat))
        if like_clauses:
            stmt = stmt.where(or_(*like_clauses))

        if filters:
            if filters.document_ids:
                stmt = stmt.where(DocumentChunkRecord.document_id.in_(filters.document_ids))
            if filters.file_format:
                stmt = stmt.where(DocumentRecord.file_format == filters.file_format.lower())
            if filters.chunk_type:
                stmt = stmt.where(DocumentChunkRecord.chunk_type == filters.chunk_type)
            if filters.page_number is not None:
                stmt = stmt.where(DocumentChunkRecord.page_number == filters.page_number)
            if filters.sheet_name:
                stmt = stmt.where(DocumentChunkRecord.sheet_name == filters.sheet_name)
            if filters.processing_status:
                stmt = stmt.where(DocumentRecord.status == filters.processing_status)
            if filters.date_from:
                stmt = stmt.where(DocumentRecord.created_at >= filters.date_from)
            if filters.date_to:
                stmt = stmt.where(DocumentRecord.created_at <= filters.date_to)

        stmt = stmt.limit(max(50, (top_k + offset) * 5))
        rows = (await self._session.execute(stmt)).all()

        hits: list[SearchHit] = []
        for chunk, filename, file_format in rows:
            base_score, heading_boost = compute_lexical_score(
                query=clean_query,
                terms=terms,
                phrases=phrases,
                text=chunk.content_text or "",
                heading=chunk.heading,
            )
            total = base_score + heading_boost
            if total <= 0.0:
                continue
            hits.append(
                SearchHit(
                    document_id=chunk.document_id,
                    chunk_id=chunk.id,
                    document_title=filename,
                    content=chunk.content_text or "",
                    excerpt=build_excerpt(chunk.content_text or "", terms or phrases),
                    heading=chunk.heading,
                    chunk_type=chunk.chunk_type,
                    file_format=file_format,
                    page_number=chunk.page_number,
                    sheet_name=chunk.sheet_name,
                    row_start=chunk.row_start,
                    row_end=chunk.row_end,
                    section_ids=list(chunk.section_ids_json or []),
                    score=total,
                    retrieval_sources=["keyword"],
                    explanation=ScoreExplanation(
                        keyword_score=total,
                        heading_boost=heading_boost,
                        sources=["keyword"],
                    ),
                )
            )

        hits.sort(key=lambda h: (-h.score, h.chunk_id))
        return hits[offset : offset + top_k]
