import re
from typing import Sequence

from app.services.rag.models import Citation, ConflictNote

CITATION_TAG_RE = re.compile(r"\[C(\d+)\]")
YEAR_VAL_RE = re.compile(r"\b(19|20)\d{2}\b")


def validate_citations(
    answer_text: str,
    available_citations: Sequence[Citation],
) -> tuple[list[Citation], list[str]]:
    """Keep only citations that exist in the actual retrieved evidence pool.

    Returns (validated_citations, invalid_tags_warnings).
    """
    by_id = {c.citation_id: c for c in available_citations}
    warnings: list[str] = []
    referenced_ids: list[str] = []
    for match in CITATION_TAG_RE.finditer(answer_text or ""):
        tag = f"C{match.group(1)}"
        if tag in by_id:
            if tag not in referenced_ids:
                referenced_ids.append(tag)
        else:
            warn = f"Removed unverified citation [{tag}] not present in retrieved evidence."
            if warn not in warnings:
                warnings.append(warn)

    if referenced_ids:
        validated = [by_id[tid] for tid in referenced_ids]
    else:
        validated = list(available_citations)
    return validated, warnings


def detect_evidence_conflicts(citations: Sequence[Citation]) -> list[ConflictNote]:
    """Conservative heuristic detector for differing years across distinct documents."""
    if len({c.document_id for c in citations}) < 2:
        return []
    year_to_docs: dict[str, set[str]] = {}
    for c in citations:
        for m in YEAR_VAL_RE.finditer(c.excerpt or ""):
            year_to_docs.setdefault(m.group(0), set()).add(c.document_id)

    distinct_years = sorted(year_to_docs.keys())
    if len(distinct_years) >= 2:
        involved_docs = sorted({d for ds in year_to_docs.values() for d in ds})
        if len(involved_docs) >= 2:
            return [
                ConflictNote(
                    topic="temporal_references",
                    values=distinct_years[:5],
                    document_ids=involved_docs[:5],
                    description=(
                        f"Multiple distinct year references ({', '.join(distinct_years[:5])}) "
                        f"found across {len(involved_docs)} source documents. Verify which version applies."
                    ),
                )
            ]
    return []


def compute_evidence_strength(citations: Sequence[Citation]) -> str:
    if not citations:
        return "none"
    top_score = max(c.retrieval_score for c in citations)
    if len(citations) >= 2 and top_score >= 0.7:
        return "strong"
    if top_score >= 0.4 or len(citations) >= 2:
        return "moderate"
    return "weak"
