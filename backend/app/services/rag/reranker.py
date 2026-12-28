from abc import ABC, abstractmethod
from typing import Sequence

from app.services.search.models import SearchHit
from app.services.search.normalizer import compute_lexical_score, tokenize_query


class RerankingProvider(ABC):
    """Abstract interface for candidate reranking."""

    model_name: str = "base"

    @abstractmethod
    async def rerank(
        self,
        query: str,
        candidates: Sequence[SearchHit],
        *,
        top_k: int = 8,
    ) -> list[SearchHit]:
        """Return deduplicated, reranked SearchHit list."""


class LexicalHybridReranker(RerankingProvider):
    """Lightweight deterministic reranker preserving original retrieval scores."""

    model_name = "rk-lexical-hybrid-reranker-v1"

    async def rerank(
        self,
        query: str,
        candidates: Sequence[SearchHit],
        *,
        top_k: int = 8,
    ) -> list[SearchHit]:
        if not candidates:
            return []
        terms = tokenize_query(query)
        seen_chunks: set[str] = set()
        scored: list[tuple[float, SearchHit]] = []

        for hit in candidates:
            if hit.chunk_id in seen_chunks:
                continue
            seen_chunks.add(hit.chunk_id)
            lex, boost = compute_lexical_score(
                query=query,
                terms=terms,
                phrases=[],
                text=hit.content or hit.excerpt,
                heading=hit.heading,
            )
            combined = 0.65 * float(hit.score) + 0.25 * min(2.0, lex) + 0.10 * min(1.0, boost)
            scored.append((combined, hit))

        scored.sort(key=lambda item: (-item[0], -item[1].score, item[1].chunk_id))
        return [item[1] for item in scored[: max(1, int(top_k))]]
