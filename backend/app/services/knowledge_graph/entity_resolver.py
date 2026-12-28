from difflib import SequenceMatcher
import re
from typing import Iterable

from app.infrastructure.database.models import KnowledgeEntityRecord
from app.services.knowledge_graph.models import AmbiguousMatch, ExtractedEntity

CORP_SUFFIX_STRIP_RE = re.compile(
    r"\b(?:inc\.?|incorporated|corp\.?|corporation|llc|ltd\.?|limited|co\.?|company|gmbh|plc)\b",
    re.I,
)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")
WHITESPACE_RE = re.compile(r"\s+")

# Well-known alias normalization map
STATIC_ALIAS_MAP: dict[str, str] = {
    "ibm": "international business machines",
    "international business machines": "international business machines",
    "msft": "microsoft",
    "microsoft": "microsoft",
    "microsoft corporation": "microsoft",
    "aws": "amazon web services",
    "amazon web services": "amazon web services",
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "google": "google",
    "google llc": "google",
}


def normalize_entity_name(name: str) -> str:
    """Normalize whitespace, punctuation, case, and common corporate suffixes."""
    if not name:
        return ""
    lowered = name.lower().strip()
    if lowered in STATIC_ALIAS_MAP:
        return STATIC_ALIAS_MAP[lowered]
    stripped = CORP_SUFFIX_STRIP_RE.sub("", lowered)
    cleaned = NON_ALNUM_RE.sub(" ", stripped)
    collapsed = WHITESPACE_RE.sub(" ", cleaned).strip()
    if collapsed in STATIC_ALIAS_MAP:
        return STATIC_ALIAS_MAP[collapsed]
    return collapsed or WHITESPACE_RE.sub(" ", lowered).strip()


def _types_compatible(type_a: str, type_b: str) -> bool:
    if type_a.lower() == type_b.lower():
        return True
    org_group = {"organization", "company"}
    tech_group = {"technology", "software"}
    if type_a.lower() in org_group and type_b.lower() in org_group:
        return True
    if type_a.lower() in tech_group and type_b.lower() in tech_group:
        return True
    return False


class EntityResolver:
    """Conservative entity resolution: exact/alias auto-merge, ambiguous flagged for review."""

    def __init__(
        self,
        *,
        auto_merge_threshold: float = 0.94,
        ambiguous_threshold: float = 0.80,
    ) -> None:
        self._auto_merge_threshold = auto_merge_threshold
        self._ambiguous_threshold = ambiguous_threshold

    def resolve(
        self,
        incoming: ExtractedEntity,
        existing_entities: Iterable[KnowledgeEntityRecord],
    ) -> tuple[KnowledgeEntityRecord | None, list[AmbiguousMatch]]:
        """Return (matched_entity_or_None, ambiguous_candidates)."""
        norm_in = normalize_entity_name(incoming.canonical_name)
        alias_norms = {normalize_entity_name(a) for a in incoming.aliases if a}
        alias_norms.add(norm_in)

        best_ambiguous: list[AmbiguousMatch] = []

        for existing in existing_entities:
            if existing.status != "active":
                continue
            if not _types_compatible(incoming.entity_type, existing.entity_type):
                continue

            existing_norm = existing.normalized_name or normalize_entity_name(existing.canonical_name)
            existing_aliases = {normalize_entity_name(a) for a in (existing.aliases_json or []) if a}
            existing_aliases.add(existing_norm)

            # 1. Exact or alias match -> safe auto-resolve
            if norm_in and (norm_in in existing_aliases or bool(alias_norms & existing_aliases)):
                return existing, []

            # 2. Similarity check (only when lengths are meaningful to avoid short-acronym collisions)
            if len(norm_in) >= 5 and len(existing_norm) >= 5:
                ratio = SequenceMatcher(None, norm_in, existing_norm).ratio()
                if ratio >= self._auto_merge_threshold:
                    return existing, []
                if ratio >= self._ambiguous_threshold:
                    best_ambiguous.append(
                        AmbiguousMatch(
                            incoming_name=incoming.canonical_name,
                            incoming_type=incoming.entity_type,
                            existing_entity_id=existing.id,
                            existing_name=existing.canonical_name,
                            existing_type=existing.entity_type,
                            similarity=ratio,
                            reason=f"Name similarity {ratio:.2f} within review band ({self._ambiguous_threshold:.2f}-{self._auto_merge_threshold:.2f}).",
                        )
                    )

        return None, best_ambiguous
