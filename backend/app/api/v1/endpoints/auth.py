from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import (
    AuthenticatedUser,
    enforce_auth_rate_limit,
    get_current_user,
    require_permission,
)
from app.infrastructure.database.session import get_db_session
from app.schemas.auth import (
    AuditLogResponse,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
    WorkspaceMemberResponse,
)
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["authentication"])


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    return AuthService(session=session, settings=settings)


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_auth_rate_limit)],
    summary="Register a new user account and default workspace",
)
async def register(
    payload: RegisterRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    return await service.register(payload)


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(enforce_auth_rate_limit)],
    summary="Authenticate with email and password",
)
async def login(
    payload: LoginRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    return await service.login(payload)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(enforce_auth_rate_limit)],
    summary="Rotate and refresh access and refresh tokens",
)
async def refresh_token(
    payload: RefreshTokenRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    return await service.refresh(payload.refresh_token)


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Logout and revoke refresh tokens",
)
async def logout(
    payload: LogoutRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    await service.logout(user_id=current_user.user_id, refresh_token=payload.refresh_token)
    return MessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get the currently authenticated user profile",
)
async def get_me(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    return await service.get_profile(
        user_id=current_user.user_id,
        workspace_id=current_user.workspace_id,
    )


@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Update current user profile",
)
async def update_me(
    payload: ProfileUpdateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    return await service.update_profile(
        user_id=current_user.user_id,
        workspace_id=current_user.workspace_id,
        payload=payload,
    )


@router.post(
    "/change-password",
    response_model=MessageResponse,
    dependencies=[Depends(enforce_auth_rate_limit)],
    summary="Change authenticated user password and revoke existing refresh tokens",
)
async def change_password(
    payload: PasswordChangeRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    await service.change_password(user_id=current_user.user_id, payload=payload)
    return MessageResponse(message="Password updated. Please sign in again on other devices.")


@router.get(
    "/workspace/members",
    response_model=list[WorkspaceMemberResponse],
    summary="List members of the active workspace (requires read permission)",
)
async def list_workspace_members(
    current_user: Annotated[AuthenticatedUser, Depends(require_permission("read"))],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> list[WorkspaceMemberResponse]:
    return await service.list_workspace_members(current_user.workspace_id)


@router.get(
    "/audit-logs",
    response_model=list[AuditLogResponse],
    summary="List immutable security audit logs for the active workspace (Owner/Admin only)",
)
async def list_audit_logs(
    current_user: Annotated[AuthenticatedUser, Depends(require_permission("manage_settings"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    action: str | None = None,
    limit: int = 50,
) -> list[AuditLogResponse]:
    audit = AuditService(session)
    rows = await audit.list_workspace_logs(
        workspace_id=current_user.workspace_id,
        action=action,
        limit=limit,
    )
    return [
        AuditLogResponse(
            id=r.id,
            workspace_id=r.workspace_id,
            user_id=r.user_id,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            status=r.status,
            detail_json=r.detail_json or {},
            created_at=r.created_at,
        )
        for r in rows
    ]
