import re
from typing import Sequence

from app.services.rag.models import QuestionAnalysis, QuestionIntent
from app.services.search.normalizer import normalize_query, tokenize_query

YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
FOLLOW_UP_PRONOUNS_RE = re.compile(
    r"\b(?:that document|this document|the previous|it|they|them|those|these two|compare these|what about|also explain)\b",
    re.I,
)


class QueryUnderstandingService:
    """Deterministic question analyzer and query rewriter (no LLM required)."""

    def analyze(
        self,
        question: str,
        *,
        history_messages: Sequence[str] | None = None,
    ) -> QuestionAnalysis:
        normalized = normalize_query(question, max_chars=1500)
        q_lower = normalized.lower()
        keywords = tokenize_query(normalized)
        temporal = [m.group(0) for m in YEAR_RE.finditer(normalized)]

        is_follow_up = bool(history_messages) and (
            bool(FOLLOW_UP_PRONOUNS_RE.search(normalized)) or len(keywords) <= 3
        )
        is_ambiguous = len(keywords) == 0 or (len(keywords) == 1 and not history_messages)

        intent = self._classify_intent(q_lower, is_follow_up=is_follow_up)
        include_graph = intent in {
            QuestionIntent.RELATIONSHIP.value,
            QuestionIntent.COMPARISON.value,
            QuestionIntent.MULTI_DOCUMENT.value,
        }

        rewritten: list[str] = [normalized] if normalized else []
        if is_follow_up and history_messages:
            prev_terms = tokenize_query(history_messages[-1])[:6]
            if prev_terms:
                combined = " ".join(dict.fromkeys([*keywords, *prev_terms]))
                if combined and combined.lower() != normalized.lower():
                    rewritten.append(combined)

        if len(keywords) >= 2 and intent == QuestionIntent.COMPARISON.value:
            kw_query = " ".join(keywords)
            if kw_query not in rewritten:
                rewritten.append(kw_query)

        return QuestionAnalysis(
            original_question=question,
            normalized_question=normalized,
            rewritten_queries=rewritten,
            intent=intent,
            keywords=keywords,
            temporal_cues=temporal,
            is_follow_up=is_follow_up,
            is_ambiguous=is_ambiguous,
            recommended_strategy="hybrid",
            include_graph_expansion=include_graph,
        )

    @staticmethod
    def _classify_intent(q_lower: str, *, is_follow_up: bool) -> str:
        if any(w in q_lower for w in ("compare", "difference between", "vs ", "versus", "contrast")):
            return QuestionIntent.COMPARISON.value
        if any(w in q_lower for w in ("summarize", "summary", "overview of", "tl;dr")):
            return QuestionIntent.SUMMARIZATION.value
        if any(w in q_lower for w in ("relationship", "connected", "related to", "works for", "depends on")):
            return QuestionIntent.RELATIONSHIP.value
        if any(w in q_lower for w in ("how to", "steps to", "procedure", "process for")):
            return QuestionIntent.PROCEDURAL.value
        if any(w in q_lower for w in ("what is", "define ", "meaning of", "definition of")):
            return QuestionIntent.DEFINITION.value
        if any(w in q_lower for w in ("across documents", "all documents", "multiple documents", "both documents")):
            return QuestionIntent.MULTI_DOCUMENT.value
        if any(w in q_lower for w in ("why ", "analyze", "impact", "cause", "evaluate")):
            return QuestionIntent.ANALYTICAL.value
        if is_follow_up:
            return QuestionIntent.FOLLOW_UP.value
        return QuestionIntent.FACTUAL.value
