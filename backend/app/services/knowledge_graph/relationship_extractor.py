from abc import ABC, abstractmethod
import re
from typing import Iterable

from app.services.knowledge_graph.models import (
    ExtractedEntity,
    ExtractedRelationship,
    RelationType,
    SourceProvenance,
    TextUnit,
)

# Directional cue patterns connecting two entities mentioned in the same sentence/text unit
RELATION_CUE_PATTERNS: list[tuple[RelationType, re.Pattern[str], int]] = [
    (RelationType.WORKS_FOR, re.compile(r"\b(?:works?\s+for|employed\s+by|joined|leads?|ceo\s+of|cto\s+of)\b", re.I), 85),
    (RelationType.LOCATED_IN, re.compile(r"\b(?:located\s+in|headquartered\s+in|based\s+in|offices?\s+in)\b", re.I), 82),
    (RelationType.CREATED, re.compile(r"\b(?:created|built|developed|authored|invented|designed)\b", re.I), 80),
    (RelationType.OWNS, re.compile(r"\b(?:owns?|acquired|purchased|holds?)\b", re.I), 80),
    (RelationType.USES, re.compile(r"\b(?:uses?|using|powered\s+by|runs?\s+on|integrates?\s+with|leverages?)\b", re.I), 78),
    (RelationType.DEPENDS_ON, re.compile(r"\b(?:depends?\s+on|requires?|relies?\s+on)\b", re.I), 78),
    (RelationType.PRODUCES, re.compile(r"\b(?:produces?|generates?|outputs?|delivers?)\b", re.I), 76),
    (RelationType.PART_OF, re.compile(r"\b(?:part\s+of|belongs?\s+to|component\s+of|module\s+of|inside)\b", re.I), 75),
    (RelationType.REFERENCES, re.compile(r"\b(?:references?|cites?|refers?\s+to)\b", re.I), 72),
    (RelationType.CONNECTED_TO, re.compile(r"\b(?:connected\s+to|linked\s+to|associated\s+with)\b", re.I), 70),
]

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


class RelationshipExtractorStrategy(ABC):
    """Pluggable interface for extracting directed relationships with traceable evidence."""

    @abstractmethod
    def extract(
        self,
        unit: TextUnit,
        entities: list[ExtractedEntity],
    ) -> list[ExtractedRelationship]:
        """Extract relationships between entities present in the given TextUnit."""


class RuleBasedRelationshipExtractor(RelationshipExtractorStrategy):
    """Extracts directed, evidence-backed relationships using lexical cue patterns."""

    def extract(
        self,
        unit: TextUnit,
        entities: list[ExtractedEntity],
    ) -> list[ExtractedRelationship]:
        if not unit.text or len(entities) < 2:
            return []

        relationships: list[ExtractedRelationship] = []
        seen_keys: set[tuple[str, str, str]] = set()
        sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(unit.text) if s.strip()]

        for sentence in sentences:
            sent_lower = sentence.lower()
            # Find which extracted entities appear in this sentence, ordered by position
            present: list[tuple[int, ExtractedEntity]] = []
            for ent in entities:
                pos = -1
                for candidate in [ent.mention, ent.canonical_name, *ent.aliases]:
                    if not candidate:
                        continue
                    idx = sent_lower.find(candidate.lower())
                    if idx != -1 and (pos == -1 or idx < pos):
                        pos = idx
                if pos != -1:
                    present.append((pos, ent))

            if len(present) < 2:
                continue

            present.sort(key=lambda item: item[0])
            # Limit pairwise fan-out per sentence to keep precision high
            for i in range(len(present)):
                for j in range(i + 1, min(len(present), i + 4)):
                    pos_a, ent_a = present[i]
                    pos_b, ent_b = present[j]
                    if ent_a.canonical_name.lower() == ent_b.canonical_name.lower():
                        continue
                    between = sentence[pos_a:pos_b] if pos_b > pos_a else sentence
                    matched_rel: tuple[RelationType, int] | None = None
                    for rel_type, pat, conf in RELATION_CUE_PATTERNS:
                        if pat.search(between):
                            matched_rel = (rel_type, conf)
                            break

                    if matched_rel is None:
                        continue

                    rel_type, conf = matched_rel
                    key = (
                        ent_a.canonical_name.lower(),
                        ent_b.canonical_name.lower(),
                        rel_type.value,
                    )
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)

                    evidence = SourceProvenance(
                        document_id=unit.document_id,
                        chunk_id=unit.chunk_id,
                        section_ids=list(unit.section_ids),
                        page_number=unit.page_number,
                        sheet_name=unit.sheet_name,
                        row_start=unit.row_start,
                        row_end=unit.row_end,
                        heading=unit.heading,
                        snippet=sentence[:240],
                    )
                    relationships.append(
                        ExtractedRelationship(
                            source_canonical=ent_a.canonical_name,
                            source_type=ent_a.entity_type,
                            target_canonical=ent_b.canonical_name,
                            target_type=ent_b.entity_type,
                            relation_type=rel_type.value,
                            confidence=conf,
                            evidence=evidence,
                        )
                    )

        return relationships


def extract_relationships_from_units(
    units_and_entities: Iterable[tuple[TextUnit, list[ExtractedEntity]]],
    strategy: RelationshipExtractorStrategy | None = None,
) -> list[ExtractedRelationship]:
    extractor = strategy or RuleBasedRelationshipExtractor()
    all_rels: list[ExtractedRelationship] = []
    for unit, ents in units_and_entities:
        try:
            all_rels.extend(extractor.extract(unit, ents))
        except Exception:
            continue
    return all_rels
