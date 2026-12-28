from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DomainEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    sequence_number: int
    event_type: str
    event_version: str
    owner_id: str
    workspace_id: str
    aggregate_type: str
    aggregate_id: str
    correlation_id: str | None = None
    causation_id: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    processing_status: str
    occurred_at: datetime
    published_at: datetime | None = None
    created_at: datetime


class OutboxEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    event_type: str
    status: str
    attempt_count: int
    max_attempts: int
    last_error: str | None = None
    next_retry_at: datetime | None = None
    published_at: datetime | None = None
    created_at: datetime


class EventDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    channel: str
    attempt_number: int
    status: str
    latency_ms: int | None = None
    error_message: str | None = None
    delivered_at: datetime | None = None
    created_at: datetime


class EventHandlerExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    handler_name: str
    status: str
    attempt_count: int
    duration_ms: int | None = None
    error_message: str | None = None
    executed_at: datetime


class DeadLetterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    event_type: str
    handler_name: str | None = None
    failure_stage: str
    attempt_count: int
    error_message: str
    status: str
    created_at: datetime


class SubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    enabled_categories_json: list[str]
    enabled_event_types_json: list[str]
    notifications_enabled: bool
    websocket_enabled: bool
    updated_at: datetime


class SubscriptionUpdateRequest(BaseModel):
    enabled_categories_json: list[str] = Field(default_factory=list)
    enabled_event_types_json: list[str] = Field(default_factory=list)
    notifications_enabled: bool = True
    websocket_enabled: bool = True


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str | None = None
    category: str
    severity: str
    title: str
    message: str
    resource_type: str | None = None
    resource_id: str | None = None
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime
