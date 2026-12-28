from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.schemas.multimodal import (
    MultimodalAssetResponse,
    MultimodalContentResponse,
    MultimodalJobResponse,
    MultimodalSegmentResponse,
)
from app.services.file_validation_service import FileValidationError
from app.services.multimodal_service import MultimodalService

router = APIRouter(prefix="/multimodal", tags=["multimodal"])


async def get_multimodal_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> MultimodalService:
    try:
        return MultimodalService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


@router.get("/capabilities", summary="Get live multimodal capability flags")
async def get_capabilities(
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> dict[str, Any]:
    return service.get_capabilities()


@router.get("/providers", summary="Get multimodal provider availability")
async def get_providers(
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> dict[str, Any]:
    return service.get_providers()


@router.get("/config", summary="Get multimodal processing configuration")
async def get_config(
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> dict[str, Any]:
    return service.get_config()


@router.post(
    "/documents/{document_id}/process",
    response_model=MultimodalJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Process a document through the multimodal pipeline",
)
async def process_document(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> MultimodalJobResponse:
    return await service.process_document(document_id, rebuild=False)


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=MultimodalJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Reprocess a document through the multimodal pipeline",
)
async def reprocess_document(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> MultimodalJobResponse:
    return await service.process_document(document_id, rebuild=True)


@router.get("/documents/{document_id}/status", summary="Get multimodal status for a document")
async def get_document_status(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> dict[str, Any]:
    return await service.get_document_status(document_id)


@router.get(
    "/documents/{document_id}/content",
    response_model=list[MultimodalContentResponse],
    summary="Get extracted multimodal content for a document",
)
async def get_document_content(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
    content_type: Annotated[str | None, Query()] = None,
) -> list[MultimodalContentResponse]:
    return await service.get_document_content(document_id, content_type=content_type)


@router.get(
    "/documents/{document_id}/assets",
    response_model=list[MultimodalAssetResponse],
    summary="Get derived media assets for a document",
)
async def get_document_assets(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> list[MultimodalAssetResponse]:
    return await service.get_document_assets(document_id)


@router.get(
    "/documents/{document_id}/segments",
    response_model=list[MultimodalSegmentResponse],
    summary="Get ordered timeline segments for a document",
)
async def get_document_segments(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
    segment_type: Annotated[str | None, Query()] = None,
) -> list[MultimodalSegmentResponse]:
    return await service.get_document_segments(document_id, segment_type=segment_type)


@router.get(
    "/documents/{document_id}/transcript",
    response_model=list[MultimodalSegmentResponse],
    summary="Get audio transcript segments for a document",
)
async def get_document_transcript(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> list[MultimodalSegmentResponse]:
    return await service.get_document_segments(document_id, segment_type="transcript")


@router.get(
    "/documents/{document_id}/tables",
    response_model=list[MultimodalContentResponse],
    summary="Get extracted tables for a document",
)
async def get_document_tables(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> list[MultimodalContentResponse]:
    return await service.get_document_content(document_id, content_type="table")


@router.get(
    "/documents/{document_id}/frames",
    response_model=list[MultimodalSegmentResponse],
    summary="Get extracted video frame segments for a document",
)
async def get_document_frames(
    document_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> list[MultimodalSegmentResponse]:
    return await service.get_document_segments(document_id, segment_type="frame")


@router.get("/jobs", response_model=list[MultimodalJobResponse], summary="List multimodal processing jobs")
async def list_jobs(
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
    job_status: Annotated[str | None, Query(alias="status")] = None,
    media_type: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[MultimodalJobResponse]:
    return await service.list_jobs(status=job_status, media_type=media_type, limit=limit)


@router.get("/jobs/{job_id}", response_model=MultimodalJobResponse, summary="Get multimodal job details")
async def get_job(
    job_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> MultimodalJobResponse:
    return await service.get_job(job_id)


@router.post("/jobs/{job_id}/retry", response_model=MultimodalJobResponse, summary="Retry a multimodal job")
async def retry_job(
    job_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> MultimodalJobResponse:
    return await service.retry_job(job_id)


@router.post("/jobs/{job_id}/cancel", response_model=MultimodalJobResponse, summary="Cancel a multimodal job")
async def cancel_job(
    job_id: str,
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> MultimodalJobResponse:
    return await service.cancel_job(job_id)


@router.get("/analytics", summary="Get multimodal processing analytics")
async def get_analytics(
    service: Annotated[MultimodalService, Depends(get_multimodal_service)],
) -> dict[str, Any]:
    return await service.get_analytics()
