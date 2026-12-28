from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class SearchMode(str, Enum):
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


@dataclass(slots=True)
class SearchFilters:
    """Validated metadata and Knowledge Graph filter set for search queries."""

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

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_ids": list(self.document_ids) if self.document_ids else None,
            "file_format": self.file_format,
            "source_type": self.source_type,
            "chunk_type": self.chunk_type,
            "section_type": self.section_type,
            "page_number": self.page_number,
            "sheet_name": self.sheet_name,
            "entity_name": self.entity_name,
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
            "processing_status": self.processing_status,
            "embedding_status": self.embedding_status,
        }


@dataclass(slots=True)
class ScoreExplanation:
    semantic_score: float | None = None
    keyword_score: float | None = None
    rrf_score: float | None = None
    hybrid_score: float | None = None
    heading_boost: float = 0.0
    semantic_rank: int | None = None
    keyword_rank: int | None = None
    sources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "semantic_score": round(self.semantic_score, 6) if self.semantic_score is not None else None,
            "keyword_score": round(self.keyword_score, 6) if self.keyword_score is not None else None,
            "rrf_score": round(self.rrf_score, 6) if self.rrf_score is not None else None,
            "hybrid_score": round(self.hybrid_score, 6) if self.hybrid_score is not None else None,
            "heading_boost": round(self.heading_boost, 6),
            "semantic_rank": self.semantic_rank,
            "keyword_rank": self.keyword_rank,
            "sources": list(self.sources),
        }


@dataclass(slots=True)
class SearchHit:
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
    section_ids: list[str] = field(default_factory=list)
    score: float = 0.0
    retrieval_sources: list[str] = field(default_factory=list)
    explanation: ScoreExplanation = field(default_factory=ScoreExplanation)
    related_entities: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "chunk_id": self.chunk_id,
            "document_title": self.document_title,
            "content": self.content,
            "excerpt": self.excerpt,
            "heading": self.heading,
            "chunk_type": self.chunk_type,
            "file_format": self.file_format,
            "page_number": self.page_number,
            "sheet_name": self.sheet_name,
            "row_start": self.row_start,
            "row_end": self.row_end,
            "section_ids": list(self.section_ids),
            "score": round(self.score, 6),
            "retrieval_sources": list(self.retrieval_sources),
            "explanation": self.explanation.to_dict(),
            "related_entities": list(self.related_entities),
        }
