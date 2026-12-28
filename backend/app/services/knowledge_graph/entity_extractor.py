from abc import ABC, abstractmethod
import re
from typing import Iterable

from app.services.knowledge_graph.models import (
    EntityCategory,
    ExtractedEntity,
    SourceProvenance,
    TextUnit,
)

# High-precision deterministic technology/software lexicon (case-insensitive match)
DEFAULT_TECHNOLOGY_TERMS: dict[str, tuple[str, EntityCategory]] = {
    "python": ("Python", EntityCategory.TECHNOLOGY),
    "typescript": ("TypeScript", EntityCategory.TECHNOLOGY),
    "javascript": ("JavaScript", EntityCategory.TECHNOLOGY),
    "fastapi": ("FastAPI", EntityCategory.SOFTWARE),
    "react": ("React", EntityCategory.SOFTWARE),
    "postgresql": ("PostgreSQL", EntityCategory.SOFTWARE),
    "postgres": ("PostgreSQL", EntityCategory.SOFTWARE),
    "neo4j": ("Neo4j", EntityCategory.SOFTWARE),
    "redis": ("Redis", EntityCategory.SOFTWARE),
    "celery": ("Celery", EntityCategory.SOFTWARE),
    "qdrant": ("Qdrant", EntityCategory.SOFTWARE),
    "docker": ("Docker", EntityCategory.SOFTWARE),
    "kubernetes": ("Kubernetes", EntityCategory.SOFTWARE),
    "graphql": ("GraphQL", EntityCategory.TECHNOLOGY),
    "sql": ("SQL", EntityCategory.TECHNOLOGY),
    "cypher": ("Cypher", EntityCategory.TECHNOLOGY),
    "sqlalchemy": ("SQLAlchemy", EntityCategory.SOFTWARE),
    "alembic": ("Alembic", EntityCategory.SOFTWARE),
    "tailwind": ("Tailwind CSS", EntityCategory.SOFTWARE),
    "vite": ("Vite", EntityCategory.SOFTWARE),
    "pytest": ("pytest", EntityCategory.SOFTWARE),
    "machine learning": ("Machine Learning", EntityCategory.CONCEPT),
    "knowledge graph": ("Knowledge Graph", EntityCategory.CONCEPT),
    "distributed processing": ("Distributed Processing", EntityCategory.CONCEPT),
    "artificial intelligence": ("Artificial Intelligence", EntityCategory.CONCEPT),
}

# Well-known alias expansions (kept intentionally narrow and factual)
KNOWN_ORG_ALIASES: dict[str, tuple[str, EntityCategory, list[str]]] = {
    "ibm": ("International Business Machines", EntityCategory.COMPANY, ["IBM"]),
    "international business machines": (
        "International Business Machines",
        EntityCategory.COMPANY,
        ["IBM"],
    ),
    "microsoft": ("Microsoft Corporation", EntityCategory.COMPANY, ["Microsoft"]),
    "microsoft corporation": ("Microsoft Corporation", EntityCategory.COMPANY, ["Microsoft"]),
    "google": ("Google LLC", EntityCategory.COMPANY, ["Google"]),
    "google llc": ("Google LLC", EntityCategory.COMPANY, ["Google"]),
    "aws": ("Amazon Web Services", EntityCategory.ORGANIZATION, ["AWS"]),
    "amazon web services": ("Amazon Web Services", EntityCategory.ORGANIZATION, ["AWS"]),
    "openai": ("OpenAI", EntityCategory.COMPANY, ["OpenAI"]),
}

COMPANY_SUFFIX_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&\-]+(?:\s+[A-Z][A-Za-z0-9&\-]+){0,3}\s+(?:Inc\.?|Corp\.?|Corporation|LLC|Ltd\.?|Limited|Technologies|Systems|Labs|Group|Foundation|Institute|University))\b"
)

LOCATION_RE = re.compile(
    r"\b(?:in|at|from|headquartered in|located in|based in)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b"
)

PERSON_ROLE_RE = re.compile(
    r"\b(?:Dr\.|Mr\.|Ms\.|Mrs\.|Prof\.|CEO|CTO|CFO|COO|VP|Director|Lead|Engineer|Founder|Author|by)\s+([A-Z][a-z]{2,}\s+[A-Z][a-z]{2,})\b"
)

STOP_WORDS_SINGLE = frozenset(
    {
        "the",
        "this",
        "that",
        "these",
        "those",
        "and",
        "for",
        "with",
        "from",
        "into",
        "over",
        "under",
        "about",
        "after",
        "before",
        "between",
        "during",
        "section",
        "chapter",
        "page",
        "table",
        "figure",
        "summary",
        "overview",
        "introduction",
        "conclusion",
        "notes",
        "example",
        "data",
        "file",
        "document",
    }
)


def _snippet(text: str, start: int, end: int, pad: int = 45) -> str:
    left = max(0, start - pad)
    right = min(len(text), end + pad)
    return " ".join(text[left:right].split())


class EntityExtractorStrategy(ABC):
    """Pluggable provider-independent interface for entity extraction."""

    @abstractmethod
    def extract(self, unit: TextUnit) -> list[ExtractedEntity]:
        """Extract entities from a single normalized TextUnit."""


class RuleBasedEntityExtractor(EntityExtractorStrategy):
    """Deterministic, high-precision entity extractor with zero external AI dependency."""

    def __init__(
        self,
        *,
        tech_terms: dict[str, tuple[str, EntityCategory]] | None = None,
        org_aliases: dict[str, tuple[str, EntityCategory, list[str]]] | None = None,
        custom_patterns: dict[str, list[re.Pattern[str]]] | None = None,
    ) -> None:
        self._tech_terms = tech_terms if tech_terms is not None else DEFAULT_TECHNOLOGY_TERMS
        self._org_aliases = org_aliases if org_aliases is not None else KNOWN_ORG_ALIASES
        self._custom_patterns = custom_patterns or {}

    def extract(self, unit: TextUnit) -> list[ExtractedEntity]:
        text = (unit.text or "").strip()
        if not text:
            return []

        results: list[ExtractedEntity] = []
        seen: set[tuple[str, str]] = set()

        def _add(
            mention: str,
            canonical: str,
            category: EntityCategory | str,
            *,
            confidence: int = 75,
            aliases: list[str] | None = None,
            start: int = 0,
            end: int = 0,
            description: str | None = None,
        ) -> None:
            cat_str = category.value if isinstance(category, EntityCategory) else str(category)
            clean_canonical = " ".join(canonical.split()).strip()
            if not clean_canonical or clean_canonical.lower() in STOP_WORDS_SINGLE:
                return
            key = (clean_canonical.lower(), cat_str)
            if key in seen:
                return
            seen.add(key)
            alias_list = list(dict.fromkeys([mention.strip(), *(aliases or [])]))
            prov = SourceProvenance(
                document_id=unit.document_id,
                chunk_id=unit.chunk_id,
                section_ids=list(unit.section_ids),
                page_number=unit.page_number,
                sheet_name=unit.sheet_name,
                row_start=unit.row_start,
                row_end=unit.row_end,
                heading=unit.heading,
                snippet=_snippet(text, start, end) if end > start else text[:120],
            )
            results.append(
                ExtractedEntity(
                    mention=mention.strip(),
                    canonical_name=clean_canonical,
                    entity_type=cat_str,
                    description=description,
                    aliases=alias_list,
                    confidence=confidence,
                    provenance=prov,
                )
            )

        # 1. Heading as a Topic entity (when meaningful)
        if unit.heading and 3 <= len(unit.heading.strip()) <= 80:
            heading_clean = " ".join(unit.heading.strip().split())
            if heading_clean.lower() not in STOP_WORDS_SINGLE:
                _add(
                    heading_clean,
                    heading_clean,
                    EntityCategory.TOPIC,
                    confidence=65,
                    description=f"Document section topic: {heading_clean}",
                )

        # 2. Known technology / software / concept lexicon
        text_lower = text.lower()
        for term, (canonical, cat) in self._tech_terms.items():
            pattern = r"\b" + re.escape(term) + r"\b"
            m = re.search(pattern, text_lower)
            if m:
                raw = text[m.start() : m.end()]
                _add(raw, canonical, cat, confidence=90, start=m.start(), end=m.end())

        # 3. Known organization/company aliases
        for alias_key, (canonical, cat, aliases) in self._org_aliases.items():
            pattern = r"\b" + re.escape(alias_key) + r"\b"
            m = re.search(pattern, text_lower)
            if m:
                raw = text[m.start() : m.end()]
                _add(
                    raw,
                    canonical,
                    cat,
                    confidence=90,
                    aliases=aliases,
                    start=m.start(),
                    end=m.end(),
                )

        # 4. Companies / organizations with explicit legal/org suffix
        for m in COMPANY_SUFFIX_RE.finditer(text):
            raw = m.group(1).strip()
            _add(raw, raw, EntityCategory.ORGANIZATION, confidence=82, start=m.start(), end=m.end())

        # 5. People introduced by title/role marker
        for m in PERSON_ROLE_RE.finditer(text):
            raw = m.group(1).strip()
            if raw.split()[0].lower() not in STOP_WORDS_SINGLE:
                _add(raw, raw, EntityCategory.PERSON, confidence=72, start=m.start(), end=m.end())

        # 6. Locations preceded by location prepositions
        for m in LOCATION_RE.finditer(text):
            raw = m.group(1).strip()
            if raw.lower() not in STOP_WORDS_SINGLE and len(raw) >= 3:
                _add(raw, raw, EntityCategory.LOCATION, confidence=68, start=m.start(), end=m.end())

        # 7. User-configured custom regex rules
        for custom_type, patterns in self._custom_patterns.items():
            for pat in patterns:
                for m in pat.finditer(text):
                    raw = m.group(0).strip()
                    if raw:
                        _add(raw, raw, custom_type, confidence=70, start=m.start(), end=m.end())

        return results


def extract_entities_from_units(
    units: Iterable[TextUnit],
    strategy: EntityExtractorStrategy | None = None,
) -> list[ExtractedEntity]:
    extractor = strategy or RuleBasedEntityExtractor()
    all_entities: list[ExtractedEntity] = []
    for unit in units:
        try:
            all_entities.extend(extractor.extract(unit))
        except Exception:
            # Guard against malformed extraction strategy outputs without breaking batch
            continue
    return all_entities
