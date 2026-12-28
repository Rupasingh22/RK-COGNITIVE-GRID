import time
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import NotFoundException
from app.infrastructure.database.models import (
    RagConversationRecord,
    RagExecutionRecord,
    RagMessageRecord,
)
from app.repositories.knowledge_graph_repository import KnowledgeGraphRepository
from app.repositories.rag_repository import RagRepository
from app.schemas.rag import (
    ConversationListResponse,
    ConversationResponse,
    RagAskRequest,
    RagAskResponse,
    RagExecutionResponse,
    RagFeedbackRequest,
    RagMessageResponse,
)
from app.services.file_validation_service import validate_scope_identifier
from app.services.rag.pipeline import RagPipeline
from app.services.search.hybrid_search import HybridSearchEngine
from app.services.search.keyword_search import KeywordSearchEngine
from app.services.search.models import SearchFilters
from app.services.search.semantic_search import SemanticSearchEngine, SemanticSearchError


class RagService:
    """High-level Phase 9 Advanced RAG orchestration service."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._repo = RagRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._kg = KnowledgeGraphRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._pipeline = RagPipeline(settings=settings)

    async def ask(self, payload: RagAskRequest) -> RagAskResponse:
        conv_id = payload.conversation_id
        history_texts: list[str] = []
        if conv_id:
            conv = await self._repo.get_conversation(conv_id)
            if conv is None:
                raise NotFoundException(f"Conversation '{conv_id}' not found.")
            msgs = await self._repo.list_messages(
                conv_id,
                limit=self._settings.rag_conversation_history_limit,
            )
            history_texts = [m.content for m in msgs if m.role == "user"]

        filters = SearchFilters(
            document_ids=payload.document_ids,
            file_format=payload.file_format,
            entity_name=payload.entity_name,
        )

        warnings: list[str] = []
        t_ret = time.monotonic()
        candidates = []
        effective_strategy = payload.retrieval_strategy
        try:
            if payload.retrieval_strategy == "keyword":
                engine = KeywordSearchEngine(
                    self._session, owner_id=self._owner_id, workspace_id=self._workspace_id
                )
                candidates = await engine.search(
                    payload.question, filters=filters, top_k=payload.top_k
                )
            elif payload.retrieval_strategy == "semantic":
                sem = SemanticSearchEngine(
                    session=self._session,
                    settings=self._settings,
                    owner_id=self._owner_id,
                    workspace_id=self._workspace_id,
                )
                try:
                    candidates = await sem.search(
                        payload.question, filters=filters, top_k=payload.top_k
                    )
                except SemanticSearchError as exc:
                    warnings.append(f"Semantic retrieval unavailable: {exc}")
            else:
                hybrid = HybridSearchEngine(
                    session=self._session,
                    settings=self._settings,
                    owner_id=self._owner_id,
                    workspace_id=self._workspace_id,
                )
                candidates, degraded, warn = await hybrid.search(
                    payload.question,
                    filters=filters,
                    top_k=payload.top_k,
                    include_entities=payload.include_graph_expansion,
                )
                if degraded:
                    effective_strategy = "keyword_fallback"
                if warn:
                    warnings.append(warn)
        except Exception as exc:
            warnings.append(f"Retrieval warning ({type(exc).__name__}).")

        retrieval_ms = int((time.monotonic() - t_ret) * 1000)

        # Optional Phase 7 KG context lines (best-effort)
        graph_lines: list[str] = []
        if payload.include_graph_expansion and candidates:
            try:
                doc_ids = {c.document_id for c in candidates[:5]}
                entities = await self._kg.list_active_entities(limit=200)
                for ent in entities:
                    if set(ent.source_doc_ids_json or []) & doc_ids:
                        graph_lines.append(
                            f"- Entity: {ent.canonical_name} ({ent.entity_type}), mentions={ent.mention_count}"
                        )
                        if len(graph_lines) >= 12:
                            break
            except Exception:
                pass

        result = await self._pipeline.execute(
            question=payload.question,
            candidates=candidates,
            history_messages=history_texts,
            graph_context_lines=graph_lines,
            retrieval_strategy=effective_strategy,
            retrieval_duration_ms=retrieval_ms,
            extra_warnings=warnings,
        )

        exec_id = f"rag_{uuid4().hex}"
        supporting_docs = sorted({c["document_id"] for c in result["citations"]})
        supporting_chunks = [c["chunk_id"] for c in result["citations"]]

        exec_rec = RagExecutionRecord(
            id=exec_id,
            conversation_id=conv_id,
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            question=payload.question,
            answer=result["answer"],
            answer_status=result["answer_status"],
            evidence_strength=result["evidence_strength"],
            retrieval_strategy=result["retrieval_strategy"],
            llm_provider=result["llm_provider"],
            llm_model=result["llm_model"],
            prompt_version=result["prompt_version"],
            retrieved_doc_ids_json=supporting_docs,
            retrieved_chunk_ids_json=supporting_chunks,
            citations_json=result["citations"],
            retrieval_details_json={
                "analysis": result["analysis"],
                "graph_context_lines": graph_lines,
            },
            warnings_json=result["warnings"],
            conflicts_json=result["conflicts"],
            candidate_count=result["candidate_count"],
            selected_context_count=result["selected_context_count"],
            citation_count=len(result["citations"]),
            context_tokens_est=result["context_tokens_est"],
            generation_tokens_est=result["generation_tokens_est"],
            retrieval_duration_ms=result["retrieval_duration_ms"],
            reranking_duration_ms=result["reranking_duration_ms"],
            generation_duration_ms=result["generation_duration_ms"],
            total_duration_ms=result["total_duration_ms"],
            error_message=result["error_message"],
        )
        await self._repo.add_execution(exec_rec)

        if conv_id:
            await self._repo.add_message(
                RagMessageRecord(
                    id=f"msg_{uuid4().hex}",
                    conversation_id=conv_id,
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    role="user",
                    content=payload.question,
                    execution_id=exec_id,
                )
            )
            await self._repo.add_message(
                RagMessageRecord(
                    id=f"msg_{uuid4().hex}",
                    conversation_id=conv_id,
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    role="assistant",
                    content=result["answer"],
                    execution_id=exec_id,
                    metadata_json={
                        "answer_status": result["answer_status"],
                        "evidence_strength": result["evidence_strength"],
                        "citation_count": len(result["citations"]),
                    },
                )
            )

        await self._session.commit()

        return RagAskResponse(
            execution_id=exec_id,
            conversation_id=conv_id,
            question=payload.question,
            answer=result["answer"],
            answer_status=result["answer_status"],
            evidence_strength=result["evidence_strength"],
            retrieval_strategy=result["retrieval_strategy"],
            citations=result["citations"],
            supporting_documents=supporting_docs,
            supporting_chunks=supporting_chunks,
            conflicts=result["conflicts"],
            warnings=result["warnings"],
            execution_statistics={
                "candidate_count": result["candidate_count"],
                "selected_context_count": result["selected_context_count"],
                "context_tokens_est": result["context_tokens_est"],
                "generation_tokens_est": result["generation_tokens_est"],
                "retrieval_duration_ms": result["retrieval_duration_ms"],
                "reranking_duration_ms": result["reranking_duration_ms"],
                "generation_duration_ms": result["generation_duration_ms"],
                "total_duration_ms": result["total_duration_ms"],
                "llm_provider": result["llm_provider"],
                "llm_model": result["llm_model"],
                "prompt_version": result["prompt_version"],
            },
        )

    async def submit_feedback(self, payload: RagFeedbackRequest) -> dict[str, Any]:
        rec = await self._repo.get_execution(payload.execution_id)
        if rec is None:
            raise NotFoundException(f"RAG execution '{payload.execution_id}' not found.")
        rec.feedback_rating = payload.rating
        rec.feedback_note = payload.note
        await self._session.commit()
        return {"execution_id": rec.id, "rating": rec.feedback_rating, "saved": True}

    # --- Conversations ---
    async def create_conversation(self, title: str) -> ConversationResponse:
        conv = RagConversationRecord(
            id=f"conv_{uuid4().hex}",
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            title=title.strip()[:256] or "New Conversation",
        )
        await self._repo.add_conversation(conv)
        await self._session.commit()
        return ConversationResponse.model_validate(conv)

    async def list_conversations(self, *, limit: int = 50, offset: int = 0) -> ConversationListResponse:
        items = await self._repo.list_conversations(limit=limit, offset=offset)
        return ConversationListResponse(
            items=[ConversationResponse.model_validate(c) for c in items],
            total=len(items),
        )

    async def get_conversation(self, conversation_id: str) -> ConversationResponse:
        conv = await self._repo.get_conversation(conversation_id)
        if conv is None:
            raise NotFoundException(f"Conversation '{conversation_id}' not found.")
        return ConversationResponse.model_validate(conv)

    async def get_conversation_messages(self, conversation_id: str) -> list[RagMessageResponse]:
        conv = await self._repo.get_conversation(conversation_id)
        if conv is None:
            raise NotFoundException(f"Conversation '{conversation_id}' not found.")
        msgs = await self._repo.list_messages(conversation_id, limit=100)
        return [RagMessageResponse.model_validate(m) for m in msgs]

    async def delete_conversation(self, conversation_id: str) -> dict[str, Any]:
        deleted = await self._repo.delete_conversation(conversation_id)
        if not deleted:
            raise NotFoundException(f"Conversation '{conversation_id}' not found.")
        await self._session.commit()
        return {"conversation_id": conversation_id, "deleted": True}

    # --- Executions ---
    async def get_execution(self, execution_id: str) -> RagExecutionResponse:
        rec = await self._repo.get_execution(execution_id)
        if rec is None:
            raise NotFoundException(f"RAG execution '{execution_id}' not found.")
        return RagExecutionResponse.model_validate(rec)

    def get_config(self) -> dict[str, Any]:
        return {
            "llm_provider": self._settings.llm_provider,
            "llm_model_name": self._settings.llm_model_name or "none",
            "context_token_budget": self._settings.rag_context_token_budget,
            "max_context_chunks": self._settings.rag_max_context_chunks,
            "conversation_history_limit": self._settings.rag_conversation_history_limit,
            "prompt_version": self._settings.rag_prompt_version,
        }

    def get_providers(self) -> dict[str, Any]:
        return {
            "active_provider": self._settings.llm_provider,
            "providers": [
                {"id": "none", "label": "Disabled (No Generation)", "requires_api_key": False},
                {"id": "openai", "label": "OpenAI Chat Completions", "requires_api_key": True},
                {"id": "ollama", "label": "Ollama (Local LLM)", "requires_api_key": False},
            ],
        }

    async def get_analytics(self) -> dict[str, Any]:
        return {
            "workspace_id": self._workspace_id,
            **(await self._repo.get_analytics_aggregates()),
        }
