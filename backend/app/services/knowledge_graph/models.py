from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class EntityCategory(str, Enum):
    PERSON = "Person"
    ORGANIZATION = "Organization"
    COMPANY = "Company"
    PRODUCT = "Product"
    TECHNOLOGY = "Technology"
    SOFTWARE = "Software"
    LOCATION = "Location"
    EVENT = "Event"
    CONCEPT = "Concept"
    TOPIC = "Topic"
    DOCUMENT = "Document"
    CUSTOM = "Custom"


class RelationType(str, Enum):
    WORKS_FOR = "WORKS_FOR"
    LOCATED_IN = "LOCATED_IN"
    OWNS = "OWNS"
    CREATED = "CREATED"
    USES = "USES"
    RELATED_TO = "RELATED_TO"
    PART_OF = "PART_OF"
    DEPENDS_ON = "DEPENDS_ON"
    PRODUCES = "PRODUCES"
    MENTIONS = "MENTIONS"
    REFERENCES = "REFERENCES"
    CONNECTED_TO = "CONNECTED_TO"


@dataclass(slots=True)
class SourceProvenance:
    """Traceable origin reference for an extracted entity or relationship."""

    document_id: str
    chunk_id: str | None = None
    section_ids: list[str] = field(default_factory=list)
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    heading: str | None = None
    snippet: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "chunk_id": self.chunk_id,
            "section_ids": list(self.section_ids),
            "page_number": self.page_number,
            "sheet_name": self.sheet_name,
            "row_start": self.row_start,
            "row_end": self.row_end,
            "heading": self.heading,
            "snippet": self.snippet,
        }


@dataclass(slots=True)
class ExtractedEntity:
    """Raw entity mention extracted from a chunk or section."""

    mention: str
    canonical_name: str
    entity_type: str
    description: str | None = None
    aliases: list[str] = field(default_factory=list)
    confidence: int = 75
    provenance: SourceProvenance | None = None


@dataclass(slots=True)
class ExtractedRelationship:
    """Directed relationship extracted between two entities with traceable evidence."""

    source_canonical: str
    source_type: str
    target_canonical: str
    target_type: str
    relation_type: str
    confidence: int = 70
    evidence: SourceProvenance | None = None
    conflict_note: str | None = None


@dataclass(slots=True)
class AmbiguousMatch:
    """Candidate match requiring human inspection instead of automatic merging."""

    incoming_name: str
    incoming_type: str
    existing_entity_id: str
    existing_name: str
    existing_type: str
    similarity: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "incoming_name": self.incoming_name,
            "incoming_type": self.incoming_type,
            "existing_entity_id": self.existing_entity_id,
            "existing_name": self.existing_name,
            "existing_type": self.existing_type,
            "similarity": round(self.similarity, 3),
            "reason": self.reason,
        }


@dataclass(slots=True)
class TextUnit:
    """Normalized Phase 5 chunk or section passed into extraction strategies."""

    document_id: str
    text: str
    chunk_id: str | None = None
    section_ids: list[str] = field(default_factory=list)
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    heading: str | None = None
