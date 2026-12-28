import math

import pytest

from app.services.search.embedding_provider import (
    DisabledEmbeddingProvider,
    EmbeddingProviderError,
    LocalHashingEmbeddingProvider,
    validate_vectors,
)
from app.services.search.embedding_service import (
    content_sha256,
    deterministic_vector_id,
)
from app.services.search.models import ScoreExplanation, SearchHit
from app.services.search.normalizer import (
    build_excerpt,
    compute_lexical_score,
    extract_phrases,
    normalize_query,
    tokenize_query,
)
from app.services.search.ranking import fuse_hybrid_rrf, normalize_scores


@pytest.mark.asyncio
async def test_local_hashing_embedding_provider_deterministic_and_normalized() -> None:
    provider = LocalHashingEmbeddingProvider(model_name="rk-local-hash-v1", dimensions=128)
    vecs1 = await provider.embed_texts(["FastAPI and Neo4j knowledge graph", "PostgreSQL full-text search"])
    vecs2 = await provider.embed_texts(["FastAPI and Neo4j knowledge graph", "PostgreSQL full-text search"])

    assert len(vecs1) == 2
    assert len(vecs1[0]) == 128
    assert vecs1 == vecs2  # Strictly deterministic

    # L2 normalized
    norm = math.sqrt(sum(v * v for v in vecs1[0]))
    assert abs(norm - 1.0) < 1e-6

    # Reject empty input
    with pytest.raises(EmbeddingProviderError):
        await provider.embed_texts(["   "])


@pytest.mark.asyncio
async def test_disabled_provider_fails_explicitly() -> None:
    provider = DisabledEmbeddingProvider()
    with pytest.raises(EmbeddingProviderError):
        await provider.embed_texts(["hello world"])


def test_validate_vectors_checks_dimensions_and_finiteness() -> None:
    with pytest.raises(EmbeddingProviderError):
        validate_vectors([[0.1, 0.2]], expected_dims=4, expected_count=1)
    with pytest.raises(EmbeddingProviderError):
        validate_vectors([[float("nan"), 0.2]], expected_dims=2, expected_count=1)
    with pytest.raises(EmbeddingProviderError):
        validate_vectors([], expected_dims=2, expected_count=1)


def test_query_normalizer_phrases_excerpt_and_lexical_score() -> None:
    q = normalize_query('  "knowledge graph"   and  FastAPI   ')
    assert q == '"knowledge graph" and FastAPI'
    assert extract_phrases(q) == ["knowledge graph"]
    tokens = tokenize_query(q)
    assert "knowledge" in tokens
    assert "fastapi" in tokens
    assert "and" not in tokens

    score, boost = compute_lexical_score(
        query="knowledge graph",
        terms=["knowledge", "graph"],
        phrases=["knowledge graph"],
        text="This enterprise knowledge graph connects entities.",
        heading="Knowledge Graph Overview",
    )
    assert score > 1.0
    assert boost > 0.3

    excerpt = build_excerpt("A " * 200 + "FastAPI engine here " + "B " * 200, ["fastapi"], max_chars=80)
    assert "FastAPI" in excerpt


def test_hybrid_rrf_merges_deduplicates_and_explains() -> None:
    kw_hits = [
        SearchHit(
            document_id="d1",
            chunk_id="c1",
            document_title="Doc 1",
            content="alpha beta",
            excerpt="alpha beta",
            score=2.5,
            retrieval_sources=["keyword"],
            explanation=ScoreExplanation(keyword_score=2.5, sources=["keyword"]),
        ),
        SearchHit(
            document_id="d2",
            chunk_id="c2",
            document_title="Doc 2",
            content="beta gamma",
            excerpt="beta gamma",
            score=1.2,
            retrieval_sources=["keyword"],
            explanation=ScoreExplanation(keyword_score=1.2, sources=["keyword"]),
        ),
    ]
    sem_hits = [
        SearchHit(
            document_id="d2",
            chunk_id="c2",
            document_title="Doc 2",
            content="beta gamma",
            excerpt="beta gamma",
            score=0.92,
            retrieval_sources=["semantic"],
            explanation=ScoreExplanation(semantic_score=0.92, sources=["semantic"]),
        ),
        SearchHit(
            document_id="d3",
            chunk_id="c3",
            document_title="Doc 3",
            content="gamma delta",
            excerpt="gamma delta",
            score=0.81,
            retrieval_sources=["semantic"],
            explanation=ScoreExplanation(semantic_score=0.81, sources=["semantic"]),
        ),
    ]

    fused = fuse_hybrid_rrf(keyword_hits=kw_hits, semantic_hits=sem_hits, top_k=5)
    assert len(fused) == 3  # Deduplicated c2
    # c2 appears in both lists so it should rank first
    assert fused[0].chunk_id == "c2"
    assert set(fused[0].retrieval_sources) == {"keyword", "semantic"}
    assert fused[0].explanation.rrf_score is not None
    assert fused[0].explanation.hybrid_score is not None
    assert normalize_scores([5.0, 5.0]) == [1.0, 1.0]


def test_deterministic_vector_id_is_scope_isolated() -> None:
    id_a = deterministic_vector_id("chk_1", "owner1", "ws1")
    id_b = deterministic_vector_id("chk_1", "owner1", "ws1")
    id_c = deterministic_vector_id("chk_1", "owner2", "ws1")
    assert id_a == id_b
    assert id_a != id_c
    assert len(content_sha256("sample")) == 64


def test_search_routes_registered() -> None:
    from app.main import app

    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/api/v1/search/keyword",
        "/api/v1/search/semantic",
        "/api/v1/search/hybrid",
        "/api/v1/search/results/{search_id}",
        "/api/v1/search/embeddings/documents/{document_id}",
        "/api/v1/search/embeddings/batch",
        "/api/v1/search/embeddings/status/{document_id}",
        "/api/v1/search/embeddings/rebuild/{document_id}",
        "/api/v1/search/vectors/health",
        "/api/v1/search/vectors/stats",
        "/api/v1/search/vectors/collections",
        "/api/v1/search/config",
        "/api/v1/search/models",
        "/api/v1/search/analytics",
    }
    missing = expected - paths
    assert not missing, f"Missing search routes: {missing}"


def test_celery_embed_task_registered() -> None:
    import app.infrastructure.tasks.tasks  # noqa: F401
    from app.infrastructure.tasks.celery_app import TASK_ROUTES, celery_app

    assert "rk_grid.tasks.embed_document" in TASK_ROUTES
    assert "rk_grid.tasks.embed_document" in celery_app.tasks
