import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import (
    AuthenticatedUser,
    authenticate_websocket_user,
    get_current_user,
)
from app.core.exceptions import AppException
from app.infrastructure.database.session import get_db_session
from app.schemas.events import (
    DeadLetterResponse,
    DomainEventResponse,
    EventDeliveryResponse,
    EventHandlerExecutionResponse,
    NotificationResponse,
    OutboxEventResponse,
    SubscriptionResponse,
    SubscriptionUpdateRequest,
)
from app.services.event_service import EventService
from app.services.events.event_hub import event_hub
from app.services.file_validation_service import FileValidationError, validate_scope_identifier

router = APIRouter(prefix="/events", tags=["events"])


async def get_event_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> EventService:
    try:
        return EventService(
            session=session,
            settings=settings,
            owner_id=current_user.owner_id,
            workspace_id=current_user.workspace_id,
        )
    except FileValidationError as exc:
        raise AppException(message=exc.message, code=exc.code, status_code=400) from exc


@router.get("/health", summary="Event pipeline & WebSocket hub health")
async def get_event_health() -> dict[str, Any]:
    return {"status": "ok", "websocket": event_hub.stats()}


@router.get("/stats", summary="Workspace event & notification observability stats")
async def get_event_stats(
    service: Annotated[EventService, Depends(get_event_service)],
) -> dict[str, Any]:
    return await service.get_stats()


@router.get("/stream", response_model=list[DomainEventResponse], summary="HTTP polling fallback stream")
async def poll_event_stream(
    service: Annotated[EventService, Depends(get_event_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[DomainEventResponse]:
    return await service.list_history(limit=limit, offset=0)


@router.get("/history", response_model=list[DomainEventResponse], summary="List workspace domain event history")
async def list_event_history(
    service: Annotated[EventService, Depends(get_event_service)],
    event_type: Annotated[str | None, Query()] = None,
    aggregate_id: Annotated[str | None, Query()] = None,
    event_status: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DomainEventResponse]:
    return await service.list_history(
        event_type=event_type,
        aggregate_id=aggregate_id,
        status=event_status,
        limit=limit,
        offset=offset,
    )


@router.get("/outbox", response_model=list[OutboxEventResponse], summary="Inspect transactional outbox queue")
async def list_outbox(
    service: Annotated[EventService, Depends(get_event_service)],
    outbox_status: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[OutboxEventResponse]:
    return await service.list_outbox(status=outbox_status, limit=limit)


@router.post("/outbox/publish", summary="Claim and publish pending outbox events")
async def publish_outbox(
    service: Annotated[EventService, Depends(get_event_service)],
) -> dict[str, int]:
    return await service.publish_outbox_now()


@router.get("/dead-letters", response_model=list[DeadLetterResponse], summary="Inspect dead-lettered events")
async def list_dead_letters(
    service: Annotated[EventService, Depends(get_event_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DeadLetterResponse]:
    return await service.list_dead_letters(limit=limit)


@router.get("/subscriptions", response_model=SubscriptionResponse, summary="Get workspace event subscriptions")
async def get_subscriptions(
    service: Annotated[EventService, Depends(get_event_service)],
) -> SubscriptionResponse:
    return await service.get_subscriptions()


@router.put("/subscriptions", response_model=SubscriptionResponse, summary="Update workspace event subscriptions")
async def update_subscriptions(
    payload: SubscriptionUpdateRequest,
    service: Annotated[EventService, Depends(get_event_service)],
) -> SubscriptionResponse:
    return await service.update_subscriptions(payload)


@router.get("/notifications", response_model=list[NotificationResponse], summary="List workspace notifications")
async def list_notifications(
    service: Annotated[EventService, Depends(get_event_service)],
    unread_only: Annotated[bool, Query()] = False,
    category: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[NotificationResponse]:
    return await service.list_notifications(
        unread_only=unread_only,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.get("/notifications/unread-count", summary="Get unread notification count")
async def get_unread_count(
    service: Annotated[EventService, Depends(get_event_service)],
) -> dict[str, int]:
    return {"unread_count": await service.unread_count()}


@router.post("/notifications/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: str,
    service: Annotated[EventService, Depends(get_event_service)],
) -> NotificationResponse:
    return await service.mark_read(notification_id)


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    service: Annotated[EventService, Depends(get_event_service)],
) -> dict[str, int]:
    return await service.mark_all_read()


@router.get("/{event_id}", response_model=DomainEventResponse, summary="Get individual domain event")
async def get_event(
    event_id: str,
    service: Annotated[EventService, Depends(get_event_service)],
) -> DomainEventResponse:
    return await service.get_event(event_id)


@router.get("/{event_id}/deliveries", response_model=list[EventDeliveryResponse])
async def get_event_deliveries(
    event_id: str,
    service: Annotated[EventService, Depends(get_event_service)],
) -> list[EventDeliveryResponse]:
    return await service.get_deliveries(event_id)


@router.get("/{event_id}/executions", response_model=list[EventHandlerExecutionResponse])
async def get_event_executions(
    event_id: str,
    service: Annotated[EventService, Depends(get_event_service)],
) -> list[EventHandlerExecutionResponse]:
    return await service.get_executions(event_id)


@router.post("/{event_id}/retry", summary="Retry a failed or dead-lettered domain event")
async def retry_event(
    event_id: str,
    service: Annotated[EventService, Depends(get_event_service)],
) -> dict[str, Any]:
    return await service.retry_event(event_id)


@router.websocket("/ws")
async def events_websocket(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    workspace_id: str | None = Query(default=None),
    reconnect: bool = Query(default=False),
) -> None:
    settings = get_settings()
    raw_token = token or websocket.headers.get("authorization")
    from app.infrastructure.database.session import get_postgres_adapter

    adapter = get_postgres_adapter(settings)
    try:
        async with adapter.session_factory() as session:
            auth_user = await authenticate_websocket_user(
                token=raw_token,
                requested_workspace_id=workspace_id,
                session=session,
                settings=settings,
            )
    except AppException:
        await websocket.close(code=1008)
        return
    except Exception:
        await websocket.close(code=1008)
        return

    resolved_owner = auth_user.owner_id
    resolved_workspace = auth_user.workspace_id

    queue = await event_hub.connect(
        websocket,
        owner_id=resolved_owner,
        workspace_id=resolved_workspace,
        is_reconnect=reconnect,
    )
    try:
        while True:
            try:
                msg = await asyncio.wait_for(
                    queue.get(),
                    timeout=float(settings.event_ws_heartbeat_seconds),
                )
                await websocket.send_json(msg)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat"})
    except WebSocketDisconnect:
        pass
    finally:
        event_hub.disconnect(websocket, owner_id=resolved_owner, workspace_id=resolved_workspace)
