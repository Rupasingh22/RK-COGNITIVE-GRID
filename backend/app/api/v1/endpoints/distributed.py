from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.schemas.distributed import (
    BatchDistributedSubmitResponse,
    DistributedJobAttemptListResponse,
    DistributedJobListResponse,
    DistributedJobResponse,
    DistributedMetricsResponse,
    QueueStatsResponse,
    StaleJobRecoveryResponse,
    SubmitBatchDistributedProcessRequest,
    SubmitDistributedProcessRequest,
    WorkersHealthResponse,
)
from app.services.distributed_processing_service import DistributedProcessingService
from app.services.file_validation_service import FileValidationError

router = APIRouter(prefix="/distributed", tags=["distributed"])


async def get_distributed_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> DistributedProcessingService:
    try:
        return DistributedProcessingService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


@router.post(
    "/jobs/process",
    response_model=DistributedJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit a document for distributed background processing",
)
async def submit_process_job(
    payload: SubmitDistributedProcessRequest,
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> DistributedJobResponse:
    job, _dedup = await service.submit_process_job(payload)
    return job


@router.post(
    "/jobs/process/batch",
    response_model=BatchDistributedSubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit multiple documents for distributed processing",
)
async def submit_batch_process_jobs(
    payload: SubmitBatchDistributedProcessRequest,
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> BatchDistributedSubmitResponse:
    return await service.submit_batch_jobs(payload)


@router.get(
    "/jobs",
    response_model=DistributedJobListResponse,
    summary="List distributed jobs with pagination and filters",
)
async def list_distributed_jobs(
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    job_status: Annotated[str | None, Query(alias="status")] = None,
    queue_name: Annotated[str | None, Query()] = None,
    task_type: Annotated[str | None, Query()] = None,
    document_id: Annotated[str | None, Query()] = None,
) -> DistributedJobListResponse:
    return await service.list_jobs(
        limit=limit,
        offset=offset,
        status=job_status,
        queue_name=queue_name,
        task_type=task_type,
        document_id=document_id,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=DistributedJobResponse,
    summary="Get distributed job details",
)
async def get_distributed_job(
    job_id: str,
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> DistributedJobResponse:
    return await service.get_job(job_id)


@router.get(
    "/jobs/{job_id}/attempts",
    response_model=DistributedJobAttemptListResponse,
    summary="Get distributed job execution attempt history",
)
async def get_distributed_job_attempts(
    job_id: str,
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> DistributedJobAttemptListResponse:
    return await service.get_job_attempts(job_id)


@router.post(
    "/jobs/{job_id}/retry",
    response_model=DistributedJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed or cancelled distributed job",
)
async def retry_distributed_job(
    job_id: str,
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> DistributedJobResponse:
    return await service.retry_job(job_id)


@router.post(
    "/jobs/{job_id}/cancel",
    response_model=DistributedJobResponse,
    summary="Cancel a queued job or request cancellation of a running job",
)
async def cancel_distributed_job(
    job_id: str,
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> DistributedJobResponse:
    return await service.cancel_job(job_id)


@router.post(
    "/jobs/recover-stale",
    response_model=StaleJobRecoveryResponse,
    summary="Detect and recover stale interrupted running jobs",
)
async def recover_stale_jobs(
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> StaleJobRecoveryResponse:
    return await service.recover_stale_jobs()


@router.get(
    "/queues/stats",
    response_model=QueueStatsResponse,
    summary="Get queue statistics across task queues",
)
async def get_queue_stats(
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> QueueStatsResponse:
    return await service.get_queue_stats()


@router.get(
    "/workers",
    response_model=WorkersHealthResponse,
    summary="Get distributed worker health and heartbeats",
)
async def get_workers_health(
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> WorkersHealthResponse:
    return await service.get_workers_health()


@router.get(
    "/metrics",
    response_model=DistributedMetricsResponse,
    summary="Get distributed processing metrics",
)
async def get_distributed_metrics(
    service: Annotated[DistributedProcessingService, Depends(get_distributed_service)],
) -> DistributedMetricsResponse:
    return await service.get_metrics()
