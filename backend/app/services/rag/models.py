from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.services.search.models import SearchHit


class AnswerStatus(str, Enum):
    ANSWERED = "answered"
    PARTIALLY_ANSWERED = "partially_answered"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CONFLICTING_EVIDENCE = "conflicting_evidence"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    FAILED = "failed"


class QuestionIntent(str, Enum):
    FACTUAL = "factual"
    DEFINITION = "definition"
    COMPARISON = "comparison"
    SUMMARIZATION = "summarization"
    MULTI_DOCUMENT = "multi_document"
    ANALYTICAL = "analytical"
    RELATIONSHIP = "relationship"
    PROCEDURAL = "procedural"
    FOLLOW_UP = "follow_up"


@dataclass(slots=True)
class QuestionAnalysis:
    original_question: str
    normalized_question: str
    rewritten_queries: list[str] = field(default_factory=list)
    intent: str = QuestionIntent.FACTUAL.value
    keywords: list[str] = field(default_factory=list)
    temporal_cues: list[str] = field(default_factory=list)
    is_follow_up: bool = False
    is_ambiguous: bool = False
    recommended_strategy: str = "hybrid"
    include_graph_expansion: bool = False


@dataclass(slots=True)
class Citation:
    citation_id: str
    document_id: str
    document_title: str
    chunk_id: str
    section_ids: list[str] = field(default_factory=list)
    heading: str | None = None
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    excerpt: str = ""
    retrieval_score: float = 0.0
    evidence_relationship: str = "supporting"

    def to_dict(self) -> dict[str, Any]:
        return {
            "citation_id": self.citation_id,
            "document_id": self.document_id,
            "document_title": self.document_title,
            "chunk_id": self.chunk_id,
            "section_ids": list(self.section_ids),
            "heading": self.heading,
            "page_number": self.page_number,
            "sheet_name": self.sheet_name,
            "row_start": self.row_start,
            "row_end": self.row_end,
            "excerpt": self.excerpt,
            "retrieval_score": round(self.retrieval_score, 6),
            "evidence_relationship": self.evidence_relationship,
        }


@dataclass(slots=True)
class ConflictNote:
    topic: str
    values: list[str]
    document_ids: list[str]
    description: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "topic": self.topic,
            "values": list(self.values),
            "document_ids": list(self.document_ids),
            "description": self.description,
        }


@dataclass(slots=True)
class ContextBundle:
    context_text: str
    selected_hits: list[SearchHit]
    citations: list[Citation]
    estimated_tokens: int
    token_budget: int
    dropped_chunks: int
    graph_context_lines: list[str] = field(default_factory=list)
