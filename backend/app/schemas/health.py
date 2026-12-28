from datetime import datetime
from pydantic import BaseModel, Field


class ComponentStatus(BaseModel):
    """Readiness status for an infrastructure or capability boundary."""

    name: str
    status: str
    configured: bool
    detail: str


class HealthResponse(BaseModel):
    """Response schema for GET /api/v1/health."""

    status: str = Field(..., examples=["ok"])
    service: str
    version: str
    environment: str
    timestamp: datetime
    uptime_seconds: float
    components: list[ComponentStatus] = Field(default_factory=list)


class StorageHealthResponse(BaseModel):
    """Response schema for GET /api/v1/health/storage."""

    status: str = Field(..., examples=["ready", "degraded"])
    timestamp: datetime
    services: list[ComponentStatus] = Field(default_factory=list)
