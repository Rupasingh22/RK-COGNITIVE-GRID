from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse, StorageHealthResponse
from app.services.health_service import HealthService

router = APIRouter(tags=["health"])


def get_health_service(settings: Settings = Depends(get_settings)) -> HealthService:
    return HealthService(settings=settings)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service Health & Readiness",
    description="Returns lightweight service status without probing external storage.",
)
async def check_health(service: HealthService = Depends(get_health_service)) -> HealthResponse:
    return service.get_health()


@router.get(
    "/health/storage",
    response_model=StorageHealthResponse,
    summary="Storage Service Readiness",
    description="Probes PostgreSQL, Neo4j, Redis, Qdrant, and local D: storage separately from /health.",
)
async def check_storage_health(
    service: HealthService = Depends(get_health_service),
) -> StorageHealthResponse:
    return await service.get_storage_health()


@router.get("/health/live", summary="Kubernetes/Container Liveness Probe")
async def liveness_probe() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready", summary="Kubernetes/Container Readiness Probe")
async def readiness_probe(
    service: HealthService = Depends(get_health_service),
) -> dict[str, str]:
    health = service.get_health()
    return {"status": "ready" if health.status == "ok" else "not_ready"}
