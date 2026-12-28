from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.schemas.processing import (
    DocumentChunkListResponse,
    DocumentChunkResponse,
    DocumentContentResponse,
    DocumentStructureResponse,
    ProcessDocumentRequest,
    ProcessingMetadataStatsResponse,
    ProcessingRunResponse,
)
from app.services.file_validation_service import FileValidationError
from app.services.processing_service import DocumentProcessingService

router = APIRouter(prefix="/processing", tags=["processing"])


async def get_processing_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> DocumentProcessingService:
    try:
        return DocumentProcessingService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


@router.post(
    "/documents/{document_id}/process",
    response_model=ProcessingRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Start Phase 5 processing for an ingested document",
)
async def process_document(
    document_id: str,
    service: Annotated[DocumentProcessingService, Depends(get_processing_service)],
    payload: ProcessDocumentRequest | None = None,
) -> ProcessingRunResponse:
    return await service.process_document(document_id, payload)


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=ProcessingRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Reprocess an eligible document safely without duplicate chunks",
)
async def reprocess_document(
    document_id: str,
    service: Annotated[DocumentProcessingService, Depends(get_processing_service)],
    payload: ProcessDocumentRequest | None = None,
) -> ProcessingRunResponse:
    return await service.process_document(document_id, payload)


@router.get(
    "/documents/{document_id}/status",
    response_model=ProcessingMetadataStatsResponse,
    summary="Get document processing status, metadata, and statistics",
)
async def get_processing_status(
    document_id: str,
    service: Annotated[DocumentProcessingService, Depends(get_processing_service)],
) -> ProcessingMetadataStatsResponse:
    return await service.get_status(document_id)


@router.get(
    "/documents/{document_id}/content",
    response_model=DocumentContentResponse,
    summary="Get normalized extracted document content",
)
async def get_document_content(
    document_id: str,
    service: Annotated[DocumentProcessingService, Depends(get_processing_service)],
) -> DocumentContentResponse:
    return await service.get_content(document_id)


@router.get(
    "/documents/{document_id}/structure",
    response_model=DocumentStructureResponse,
    summary="Get extracted document structure (pages, headings, tables, sheets, records)",
)
async def get_document_structure(
    document_id: str,
    service: Annotated[DocumentProcessingService, Depends(get_processing_service)],
    section_type: Annotated[str | None, Query()] = None,
    page_number: Annotated[int | None, Query(ge=1)] = None,
    sheet_name: Annotated[str | None, Query()] = None,
) -> DocumentStructureResponse:
    return await service.get_structure(
        document_id,
        section_type=section_type,
        page_number=page_number,
        sheet_name=sheet_name,
    )


@router.get(
    "/documents/{document_id}/chunks",
    response_model=DocumentChunkListResponse,
    summary="List semantic-aware document chunks",
)
async def list_document_chunks(
    document_id: str,
    service: Annotated[DocumentProcessingService, Depends(get_processing_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentChunkListResponse:
    return await service.list_chunks(document_id, limit=limit, offset=offset)


@router.get(
    "/documents/{document_id}/chunks/{chunk_id}",
    response_model=DocumentChunkResponse,
    summary="Get a single document chunk with provenance",
)
async def get_document_chunk(
    document_id: str,
    chunk_id: str,
    service: Annotated[DocumentProcessingService, Depends(get_processing_service)],
) -> DocumentChunkResponse:
    return await service.get_chunk(document_id, chunk_id)
