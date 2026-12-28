from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.schemas.rag import (
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationResponse,
    RagAskRequest,
    RagAskResponse,
    RagExecutionResponse,
    RagFeedbackRequest,
    RagMessageResponse,
)
from app.services.file_validation_service import FileValidationError
from app.services.rag_service import RagService

router = APIRouter(prefix="/rag", tags=["rag"])


async def get_rag_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> RagService:
    try:
        return RagService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


# --- Question Answering ---
@router.post("/ask", response_model=RagAskResponse, summary="Ask an evidence-grounded question over workspace documents")
async def ask_question(
    payload: RagAskRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> RagAskResponse:
    return await service.ask(payload)


@router.post("/answer/feedback", summary="Submit rating/feedback for a RAG execution")
async def submit_feedback(
    payload: RagFeedbackRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    return await service.submit_feedback(payload)


# --- Conversations ---
@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new RAG conversation",
)
async def create_conversation(
    payload: ConversationCreateRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> ConversationResponse:
    return await service.create_conversation(payload.title)


@router.get("/conversations", response_model=ConversationListResponse, summary="List workspace RAG conversations")
async def list_conversations(
    service: Annotated[RagService, Depends(get_rag_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationListResponse:
    return await service.list_conversations(limit=limit, offset=offset)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse, summary="Get conversation details")
async def get_conversation(
    conversation_id: str,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> ConversationResponse:
    return await service.get_conversation(conversation_id)


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[RagMessageResponse],
    summary="List messages in a conversation",
)
async def get_conversation_messages(
    conversation_id: str,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> list[RagMessageResponse]:
    return await service.get_conversation_messages(conversation_id)


@router.delete("/conversations/{conversation_id}", summary="Delete a conversation and its message history")
async def delete_conversation(
    conversation_id: str,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    return await service.delete_conversation(conversation_id)


# --- Evidence & Executions ---
@router.get("/executions/{execution_id}", response_model=RagExecutionResponse, summary="Get RAG execution audit details")
async def get_execution(
    execution_id: str,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> RagExecutionResponse:
    return await service.get_execution(execution_id)


@router.get("/executions/{execution_id}/citations", summary="Get validated citations for a RAG execution")
async def get_execution_citations(
    execution_id: str,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    rec = await service.get_execution(execution_id)
    return {"execution_id": rec.id, "citations": rec.citations_json, "total": len(rec.citations_json)}


@router.get("/executions/{execution_id}/retrieval", summary="Get retrieval metadata for a RAG execution")
async def get_execution_retrieval(
    execution_id: str,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    rec = await service.get_execution(execution_id)
    return {
        "execution_id": rec.id,
        "retrieval_strategy": rec.retrieval_strategy,
        "retrieved_document_ids": rec.retrieved_doc_ids_json,
        "retrieved_chunk_ids": rec.retrieved_chunk_ids_json,
        "details": rec.retrieval_details_json,
    }


# --- Configuration & Analytics ---
@router.get("/config", summary="Get active RAG configuration")
async def get_rag_config(
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    return service.get_config()


@router.get("/providers", summary="List supported LLM providers")
async def get_rag_providers(
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    return service.get_providers()


@router.get("/models", summary="Get active LLM model information")
async def get_rag_models(
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    cfg = service.get_config()
    return {
        "provider": cfg["llm_provider"],
        "model_name": cfg["llm_model_name"],
        "prompt_version": cfg["prompt_version"],
    }


@router.get("/analytics", summary="Get RAG execution analytics")
async def get_rag_analytics(
    service: Annotated[RagService, Depends(get_rag_service)],
) -> dict[str, Any]:
    return await service.get_analytics()
