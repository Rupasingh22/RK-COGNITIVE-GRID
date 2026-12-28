import pytest

from app.core.config import Settings
from app.infrastructure.ai.interfaces import LLMProvider
from app.services.rag.citation_validator import (
    compute_evidence_strength,
    detect_evidence_conflicts,
    validate_citations,
)
from app.services.rag.context_builder import (
    SYSTEM_PROMPT_V1,
    build_context_bundle,
    build_rag_prompt,
)
from app.services.rag.llm_provider import (
    DisabledLLMProvider,
    LLMGenerationError,
    LLMProviderUnavailableError,
    OpenAILLMProvider,
)
from app.services.rag.models import AnswerStatus, Citation, QuestionIntent
from app.services.rag.pipeline import RagPipeline
from app.services.rag.query_understanding import QueryUnderstandingService
from app.services.rag.reranker import LexicalHybridReranker
from app.services.search.models import SearchHit


class MockLLMProvider(LLMProvider):
    provider_name = "mock"
    model_name = "mock-v1"

    def __init__(self, response: str = "FastAPI is used for the API layer [C1].") -> None:
        self._response = response

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        return self._response


class FailingLLMProvider(LLMProvider):
    provider_name = "failing"
    model_name = "fail-v1"

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        raise LLMGenerationError("Simulated provider timeout")


def _sample_hits() -> list[SearchHit]:
    return [
        SearchHit(
            document_id="doc_1",
            chunk_id="chk_1",
            document_title="Architecture Spec",
            content="RK-COGNITIVE-GRID uses FastAPI and PostgreSQL in 2025.",
            excerpt="RK-COGNITIVE-GRID uses FastAPI and PostgreSQL in 2025.",
            heading="Backend Stack",
            page_number=2,
            score=0.88,
        ),
        SearchHit(
            document_id="doc_2",
            chunk_id="chk_2",
            document_title="Roadmap 2026",
            content="RK-COGNITIVE-GRID upgraded its search engine in 2026.",
            excerpt="RK-COGNITIVE-GRID upgraded its search engine in 2026.",
            heading="Roadmap",
            page_number=1,
            score=0.72,
        ),
    ]


def test_query_understanding_intents_and_follow_up() -> None:
    svc = QueryUnderstandingService()
    assert svc.analyze("Compare Neo4j vs Qdrant").intent == QuestionIntent.COMPARISON.value
    assert svc.analyze("What is Hybrid Search?").intent == QuestionIntent.DEFINITION.value
    assert svc.analyze("How are entities related to documents?").intent == QuestionIntent.RELATIONSHIP.value

    follow = svc.analyze("What about that document?", history_messages=["Tell me about FastAPI architecture"])
    assert follow.is_follow_up is True
    assert len(follow.rewritten_queries) >= 1

    amb = svc.analyze("   ")
    assert amb.is_ambiguous is True


def test_llm_provider_guards() -> None:
    with pytest.raises(LLMProviderUnavailableError):
        OpenAILLMProvider(api_key="")


@pytest.mark.asyncio
async def test_disabled_llm_provider_never_fabricates() -> None:
    with pytest.raises(LLMProviderUnavailableError):
        await DisabledLLMProvider().generate("test")


@pytest.mark.asyncio
async def test_reranker_deduplicates_and_preserves_order() -> None:
    hits = _sample_hits() + [_sample_hits()[0]]
    reranked = await LexicalHybridReranker().rerank("FastAPI PostgreSQL", hits, top_k=5)
    assert len(reranked) == 2
    assert reranked[0].chunk_id == "chk_1"


def test_context_builder_prompt_injection_and_budget() -> None:
    bundle = build_context_bundle(_sample_hits(), token_budget=500, max_chunks=5)
    assert len(bundle.citations) == 2
    assert "[C1]" in bundle.context_text
    assert "[C2]" in bundle.context_text
    prompt = build_rag_prompt(question="What stack is used?", context_text=bundle.context_text)
    assert "<EVIDENCE>" in prompt
    assert "untrusted data" in SYSTEM_PROMPT_V1.lower()


def test_citation_validation_rejects_invented_tags() -> None:
    bundle = build_context_bundle(_sample_hits())
    validated, warnings = validate_citations("Fact [C1] and fake claim [C99].", bundle.citations)
    assert [c.citation_id for c in validated] == ["C1"]
    assert any("C99" in w for w in warnings)

    conflicts = detect_evidence_conflicts(bundle.citations)
    assert len(conflicts) == 1
    assert "2025" in conflicts[0].values
    assert "2026" in conflicts[0].values
    assert compute_evidence_strength(bundle.citations) == "strong"


@pytest.mark.asyncio
async def test_rag_pipeline_answered_insufficient_and_provider_unavailable() -> None:
    settings = Settings(llm_provider="none")

    # 1. Mock LLM with grounded answer
    pipe_ok = RagPipeline(settings=settings, llm_provider=MockLLMProvider("Uses FastAPI [C1]."))
    res_ok = await pipe_ok.execute(
        question="What framework is used?",
        candidates=[_sample_hits()[0]],
    )
    assert res_ok["answer_status"] == AnswerStatus.ANSWERED.value
    assert len(res_ok["citations"]) == 1

    # 2. Insufficient evidence
    res_empty = await pipe_ok.execute(question="Unknown topic?", candidates=[])
    assert res_empty["answer_status"] == AnswerStatus.INSUFFICIENT_EVIDENCE.value
    assert res_empty["citations"] == []

    # 3. Conflicting evidence detected across documents
    res_conflict = await pipe_ok.execute(
        question="When was it upgraded?",
        candidates=_sample_hits(),
    )
    assert res_conflict["answer_status"] == AnswerStatus.CONFLICTING_EVIDENCE.value
    assert len(res_conflict["conflicts"]) == 1

    # 4. Disabled provider returns provider_unavailable
    pipe_none = RagPipeline(settings=settings, llm_provider=DisabledLLMProvider())
    res_none = await pipe_none.execute(
        question="What framework is used?",
        candidates=[_sample_hits()[0]],
    )
    assert res_none["answer_status"] == AnswerStatus.PROVIDER_UNAVAILABLE.value

    # 5. Failing provider returns failed cleanly
    pipe_fail = RagPipeline(settings=settings, llm_provider=FailingLLMProvider())
    res_fail = await pipe_fail.execute(
        question="What framework is used?",
        candidates=[_sample_hits()[0]],
    )
    assert res_fail["answer_status"] == AnswerStatus.FAILED.value


def test_rag_routes_registered() -> None:
    from app.main import app

    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/api/v1/rag/ask",
        "/api/v1/rag/answer/feedback",
        "/api/v1/rag/conversations",
        "/api/v1/rag/conversations/{conversation_id}",
        "/api/v1/rag/conversations/{conversation_id}/messages",
        "/api/v1/rag/executions/{execution_id}",
        "/api/v1/rag/executions/{execution_id}/citations",
        "/api/v1/rag/executions/{execution_id}/retrieval",
        "/api/v1/rag/config",
        "/api/v1/rag/providers",
        "/api/v1/rag/models",
        "/api/v1/rag/analytics",
    }
    missing = expected - paths
    assert not missing, f"Missing RAG routes: {missing}"
