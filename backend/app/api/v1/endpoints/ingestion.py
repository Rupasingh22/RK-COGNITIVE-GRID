from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.redis_store import RedisCacheStore
from app.infrastructure.database.session import get_db_session
from app.schemas.ingestion import (
    BatchIngestionUploadResponse,
    DataSourceCreate,
    DataSourceListResponse,
    DataSourceResponse,
    DocumentListResponse,
    DocumentResponse,
    IngestionJobListResponse,
    IngestionJobResponse,
    IngestionRetryResponse,
    IngestionStatsResponse,
    IngestionUploadResult,
)
from app.services.file_validation_service import FileValidationError
from app.services.ingestion_service import IngestionService

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


async def get_ingestion_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AsyncIterator[IngestionService]:
    cache = RedisCacheStore(settings.redis_url) if settings.redis_configured else None
    try:
        try:
            service = IngestionService(
                session=session,
                settings=settings,
                owner_id=current_user.owner_id,
                workspace_id=current_user.workspace_id,
                cache=cache,
            )
        except FileValidationError as exc:
            raise AppException(message=exc.message, code=exc.code, status_code=400) from exc
        yield service
    finally:
        if cache is not None:
            await cache.close()


@router.post(
    "/sources",
    response_model=DataSourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a data source",
)
async def register_data_source(
    payload: DataSourceCreate,
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> DataSourceResponse:
    return await service.register_source(payload)


@router.get(
    "/sources",
    response_model=DataSourceListResponse,
    summary="List registered data sources",
)
async def list_data_sources(
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DataSourceListResponse:
    return await service.list_sources(limit=limit, offset=offset)


@router.post(
    "/upload",
    response_model=IngestionUploadResult,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a single document",
)
async def upload_document(
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
    file: Annotated[UploadFile, File(...)],
    source_id: Annotated[str | None, Form()] = None,
) -> IngestionUploadResult:
    content = await file.read()
    result = await service.ingest_bytes(
        filename=file.filename,
        content=content,
        source_id=source_id or None,
    )
    if not result.accepted:
        code_status = status.HTTP_413_CONTENT_TOO_LARGE if result.error_code == "FILE_TOO_LARGE" else status.HTTP_400_BAD_REQUEST
        raise AppException(
            message=result.error_message or result.message,
            code=result.error_code or "INVALID_FILE",
            status_code=code_status,
        )
    return result


@router.post(
    "/upload/batch",
    response_model=BatchIngestionUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload and ingest multiple documents",
)
async def upload_documents_batch(
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
    files: Annotated[list[UploadFile], File(...)],
    source_id: Annotated[str | None, Form()] = None,
) -> BatchIngestionUploadResponse:
    loaded: list[tuple[str | None, bytes]] = []
    for item in files:
        content = await item.read()
        loaded.append((item.filename, content))
    return await service.ingest_batch(files=loaded, source_id=source_id or None)


@router.get(
    "/documents",
    response_model=DocumentListResponse,
    summary="List ingested documents",
)
async def list_documents(
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    doc_status: Annotated[str | None, Query(alias="status")] = None,
    file_format: Annotated[str | None, Query()] = None,
    source_id: Annotated[str | None, Query()] = None,
) -> DocumentListResponse:
    return await service.list_documents(
        limit=limit,
        offset=offset,
        status=doc_status,
        file_format=file_format,
        source_id=source_id,
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Get document details",
)
async def get_document(
    document_id: str,
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> DocumentResponse:
    return await service.get_document(document_id)


@router.get(
    "/jobs",
    response_model=IngestionJobListResponse,
    summary="List ingestion jobs",
)
async def list_jobs(
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    job_status: Annotated[str | None, Query(alias="status")] = None,
) -> IngestionJobListResponse:
    return await service.list_jobs(limit=limit, offset=offset, status=job_status)


@router.get(
    "/jobs/{job_id}",
    response_model=IngestionJobResponse,
    summary="Get ingestion job status",
)
async def get_job(
    job_id: str,
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> IngestionJobResponse:
    return await service.get_job(job_id)


@router.post(
    "/jobs/{job_id}/retry",
    response_model=IngestionRetryResponse,
    summary="Retry a failed ingestion job",
)
async def retry_job(
    job_id: str,
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> IngestionRetryResponse:
    return await service.retry_job(job_id)


@router.get(
    "/stats",
    response_model=IngestionStatsResponse,
    summary="Get ingestion statistics",
)
async def get_ingestion_stats(
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> IngestionStatsResponse:
    return await service.get_stats()
