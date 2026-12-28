import time
from typing import Any, Sequence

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
    LLMGenerationError,
    LLMProviderUnavailableError,
    build_llm_provider,
)
from app.services.rag.models import AnswerStatus, QuestionAnalysis
from app.services.rag.query_understanding import QueryUnderstandingService
from app.services.rag.reranker import LexicalHybridReranker, RerankingProvider
from app.services.search.models import SearchHit


class RagPipeline:
    """Orchestrates query understanding, retrieval, reranking, context assembly, generation, and validation."""

    def __init__(
        self,
        *,
        settings: Settings,
        llm_provider: LLMProvider | None = None,
        reranker: RerankingProvider | None = None,
        query_analyzer: QueryUnderstandingService | None = None,
    ) -> None:
        self._settings = settings
        self._llm = llm_provider
        self._reranker = reranker or LexicalHybridReranker()
        self._analyzer = query_analyzer or QueryUnderstandingService()

    async def execute(
        self,
        *,
        question: str,
        candidates: Sequence[SearchHit],
        history_messages: Sequence[str] | None = None,
        graph_context_lines: Sequence[str] | None = None,
        retrieval_strategy: str = "hybrid",
        retrieval_duration_ms: int = 0,
        extra_warnings: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        t_start = time.monotonic()
        analysis: QuestionAnalysis = self._analyzer.analyze(
            question,
            history_messages=history_messages,
        )
        warnings: list[str] = list(extra_warnings or [])

        # Rerank
        t_rr = time.monotonic()
        reranked = await self._reranker.rerank(
            analysis.normalized_question,
            candidates,
            top_k=self._settings.rag_max_context_chunks,
        )
        reranking_ms = int((time.monotonic() - t_rr) * 1000)

        # Build context
        bundle = build_context_bundle(
            reranked,
            token_budget=self._settings.rag_context_token_budget,
            max_chunks=self._settings.rag_max_context_chunks,
            graph_context_lines=graph_context_lines,
        )

        # Detect conflicts
        conflicts = detect_evidence_conflicts(bundle.citations)
        evidence_strength = compute_evidence_strength(bundle.citations)

        provider = self._llm
        if provider is None:
            try:
                provider = build_llm_provider(self._settings)
            except LLMProviderUnavailableError as exc:
                warnings.append(str(exc))
                return self._pack(
                    question=question,
                    answer=str(exc),
                    status=AnswerStatus.PROVIDER_UNAVAILABLE,
                    analysis=analysis,
                    strategy=retrieval_strategy,
                    citations=bundle.citations,
                    conflicts=conflicts,
                    evidence_strength=evidence_strength,
                    warnings=warnings,
                    provider_name=self._settings.llm_provider,
                    model_name=self._settings.llm_model_name,
                    candidate_count=len(candidates),
                    selected_count=len(bundle.selected_hits),
                    context_tokens=bundle.estimated_tokens,
                    retrieval_ms=retrieval_duration_ms,
                    reranking_ms=reranking_ms,
                    generation_ms=0,
                    total_ms=int((time.monotonic() - t_start) * 1000),
                    error_message=str(exc),
                )

        provider_name = str(getattr(provider, "provider_name", self._settings.llm_provider))
        model_name = str(getattr(provider, "model_name", self._settings.llm_model_name))

        # Insufficient evidence guard — never hallucinate
        if not bundle.selected_hits:
            msg = (
                "Insufficient evidence found in the current workspace documents to answer this question. "
                "Please ensure relevant documents are uploaded, processed, and indexed."
            )
            return self._pack(
                question=question,
                answer=msg,
                status=AnswerStatus.INSUFFICIENT_EVIDENCE,
                analysis=analysis,
                strategy=retrieval_strategy,
                citations=[],
                conflicts=[],
                evidence_strength="none",
                warnings=warnings,
                provider_name=provider_name,
                model_name=model_name,
                candidate_count=len(candidates),
                selected_count=0,
                context_tokens=0,
                retrieval_ms=retrieval_duration_ms,
                reranking_ms=reranking_ms,
                generation_ms=0,
                total_ms=int((time.monotonic() - t_start) * 1000),
            )

        # Generate answer
        prompt = build_rag_prompt(
            question=analysis.normalized_question,
            context_text=bundle.context_text,
        )
        t_gen = time.monotonic()
        try:
            answer_text = await provider.generate(prompt, system_prompt=SYSTEM_PROMPT_V1)
        except LLMProviderUnavailableError as exc:
            gen_ms = int((time.monotonic() - t_gen) * 1000)
            warnings.append(str(exc))
            return self._pack(
                question=question,
                answer=str(exc),
                status=AnswerStatus.PROVIDER_UNAVAILABLE,
                analysis=analysis,
                strategy=retrieval_strategy,
                citations=bundle.citations,
                conflicts=conflicts,
                evidence_strength=evidence_strength,
                warnings=warnings,
                provider_name=provider_name,
                model_name=model_name,
                candidate_count=len(candidates),
                selected_count=len(bundle.selected_hits),
                context_tokens=bundle.estimated_tokens,
                retrieval_ms=retrieval_duration_ms,
                reranking_ms=reranking_ms,
                generation_ms=gen_ms,
                total_ms=int((time.monotonic() - t_start) * 1000),
                error_message=str(exc),
            )
        except LLMGenerationError as exc:
            gen_ms = int((time.monotonic() - t_gen) * 1000)
            warnings.append(str(exc))
            return self._pack(
                question=question,
                answer=f"Answer generation failed: {exc}",
                status=AnswerStatus.FAILED,
                analysis=analysis,
                strategy=retrieval_strategy,
                citations=bundle.citations,
                conflicts=conflicts,
                evidence_strength=evidence_strength,
                warnings=warnings,
                provider_name=provider_name,
                model_name=model_name,
                candidate_count=len(candidates),
                selected_count=len(bundle.selected_hits),
                context_tokens=bundle.estimated_tokens,
                retrieval_ms=retrieval_duration_ms,
                reranking_ms=reranking_ms,
                generation_ms=gen_ms,
                total_ms=int((time.monotonic() - t_start) * 1000),
                error_message=str(exc),
            )
        gen_ms = int((time.monotonic() - t_gen) * 1000)

        validated_citations, cite_warnings = validate_citations(answer_text, bundle.citations)
        warnings.extend(cite_warnings)

        if conflicts:
            status = AnswerStatus.CONFLICTING_EVIDENCE
        elif "insufficient evidence" in answer_text.lower():
            status = AnswerStatus.INSUFFICIENT_EVIDENCE
        elif cite_warnings or analysis.is_ambiguous:
            status = AnswerStatus.PARTIALLY_ANSWERED
        else:
            status = AnswerStatus.ANSWERED

        return self._pack(
            question=question,
            answer=answer_text,
            status=status,
            analysis=analysis,
            strategy=retrieval_strategy,
            citations=validated_citations,
            conflicts=conflicts,
            evidence_strength=evidence_strength,
            warnings=warnings,
            provider_name=provider_name,
            model_name=model_name,
            candidate_count=len(candidates),
            selected_count=len(bundle.selected_hits),
            context_tokens=bundle.estimated_tokens,
            retrieval_ms=retrieval_duration_ms,
            reranking_ms=reranking_ms,
            generation_ms=gen_ms,
            total_ms=int((time.monotonic() - t_start) * 1000),
            generation_tokens=max(1, len(answer_text) // 4),
        )

    def _pack(
        self,
        *,
        question: str,
        answer: str,
        status: AnswerStatus,
        analysis: QuestionAnalysis,
        strategy: str,
        citations: list,
        conflicts: list,
        evidence_strength: str,
        warnings: list[str],
        provider_name: str,
        model_name: str,
        candidate_count: int,
        selected_count: int,
        context_tokens: int,
        retrieval_ms: int,
        reranking_ms: int,
        generation_ms: int,
        total_ms: int,
        generation_tokens: int = 0,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        return {
            "question": question,
            "answer": answer,
            "answer_status": status.value,
            "evidence_strength": evidence_strength,
            "retrieval_strategy": strategy,
            "analysis": {
                "intent": analysis.intent,
                "keywords": analysis.keywords,
                "is_follow_up": analysis.is_follow_up,
                "is_ambiguous": analysis.is_ambiguous,
                "include_graph_expansion": analysis.include_graph_expansion,
            },
            "citations": [c.to_dict() for c in citations],
            "conflicts": [c.to_dict() for c in conflicts],
            "warnings": warnings,
            "llm_provider": provider_name,
            "llm_model": model_name,
            "prompt_version": self._settings.rag_prompt_version,
            "candidate_count": candidate_count,
            "selected_context_count": selected_count,
            "context_tokens_est": context_tokens,
            "generation_tokens_est": generation_tokens,
            "retrieval_duration_ms": retrieval_ms,
            "reranking_duration_ms": reranking_ms,
            "generation_duration_ms": generation_ms,
            "total_duration_ms": total_ms,
            "error_message": error_message,
        }
