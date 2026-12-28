from typing import Sequence

from app.services.search.models import ScoreExplanation, SearchHit


def normalize_scores(scores: Sequence[float]) -> list[float]:
    if not scores:
        return []
    max_s = max(scores)
    min_s = min(scores)
    if max_s <= 0.0:
        return [0.0 for _ in scores]
    if max_s == min_s:
        return [1.0 for _ in scores]
    return [(s - min_s) / (max_s - min_s) for s in scores]


def fuse_hybrid_rrf(
    *,
    keyword_hits: Sequence[SearchHit],
    semantic_hits: Sequence[SearchHit],
    rrf_k: int = 60,
    keyword_weight: float = 0.4,
    semantic_weight: float = 0.6,
    top_k: int = 10,
) -> list[SearchHit]:
    """Merge keyword & semantic results using Reciprocal Rank Fusion + weighted signals.

    Deterministic tie-breaking: (-hybrid_score, -semantic_score, chunk_id).
    """
    k = max(1, int(rrf_k))
    kw_norm = normalize_scores([h.score for h in keyword_hits])
    sem_norm = normalize_scores([h.score for h in semantic_hits])

    merged: dict[str, SearchHit] = {}
    kw_rank_map: dict[str, tuple[int, float, float]] = {}
    sem_rank_map: dict[str, tuple[int, float, float]] = {}

    for rank, (hit, norm_s) in enumerate(zip(keyword_hits, kw_norm), start=1):
        kw_rank_map[hit.chunk_id] = (rank, hit.score, norm_s)
        merged[hit.chunk_id] = SearchHit(
            document_id=hit.document_id,
            chunk_id=hit.chunk_id,
            document_title=hit.document_title,
            content=hit.content,
            excerpt=hit.excerpt,
            heading=hit.heading,
            chunk_type=hit.chunk_type,
            file_format=hit.file_format,
            page_number=hit.page_number,
            sheet_name=hit.sheet_name,
            row_start=hit.row_start,
            row_end=hit.row_end,
            section_ids=list(hit.section_ids),
            score=0.0,
            retrieval_sources=["keyword"],
            explanation=ScoreExplanation(
                keyword_score=hit.score,
                keyword_rank=rank,
                heading_boost=hit.explanation.heading_boost,
                sources=["keyword"],
            ),
            related_entities=list(hit.related_entities),
        )

    for rank, (hit, norm_s) in enumerate(zip(semantic_hits, sem_norm), start=1):
        sem_rank_map[hit.chunk_id] = (rank, hit.score, norm_s)
        if hit.chunk_id in merged:
            existing = merged[hit.chunk_id]
            if "semantic" not in existing.retrieval_sources:
                existing.retrieval_sources.append("semantic")
            existing.explanation.semantic_score = hit.score
            existing.explanation.semantic_rank = rank
            existing.explanation.sources = list(existing.retrieval_sources)
        else:
            merged[hit.chunk_id] = SearchHit(
                document_id=hit.document_id,
                chunk_id=hit.chunk_id,
                document_title=hit.document_title,
                content=hit.content,
                excerpt=hit.excerpt,
                heading=hit.heading,
                chunk_type=hit.chunk_type,
                file_format=hit.file_format,
                page_number=hit.page_number,
                sheet_name=hit.sheet_name,
                row_start=hit.row_start,
                row_end=hit.row_end,
                section_ids=list(hit.section_ids),
                score=0.0,
                retrieval_sources=["semantic"],
                explanation=ScoreExplanation(
                    semantic_score=hit.score,
                    semantic_rank=rank,
                    sources=["semantic"],
                ),
                related_entities=list(hit.related_entities),
            )

    w_sum = max(1e-9, keyword_weight + semantic_weight)
    kw_w = keyword_weight / w_sum
    sem_w = semantic_weight / w_sum

    fused: list[SearchHit] = []
    for cid, hit in merged.items():
        rrf = 0.0
        weighted = 0.0
        if cid in kw_rank_map:
            r, _raw, norm_s = kw_rank_map[cid]
            rrf += kw_w * (1.0 / (k + r))
            weighted += kw_w * norm_s
        if cid in sem_rank_map:
            r, _raw, norm_s = sem_rank_map[cid]
            rrf += sem_w * (1.0 / (k + r))
            weighted += sem_w * norm_s
        # Blend normalized RRF (scaled to ~0-1) with normalized weighted score
        rrf_scaled = rrf * (k + 1)
        hybrid_score = 0.65 * rrf_scaled + 0.35 * weighted
        hit.score = hybrid_score
        hit.explanation.rrf_score = rrf
        hit.explanation.hybrid_score = hybrid_score
        fused.append(hit)

    fused.sort(
        key=lambda h: (
            -h.score,
            -(h.explanation.semantic_score or 0.0),
            -(h.explanation.keyword_score or 0.0),
            h.chunk_id,
        )
    )
    return fused[: max(1, int(top_k))]
