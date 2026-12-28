from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import AppException
from app.core.security import (
    SlidingWindowRateLimiter,
    WorkspaceRole,
    decode_jwt_token,
    has_permission,
    validate_production_secret,
)
from app.infrastructure.database.models import UserRecord, WorkspaceMemberRecord
from app.infrastructure.database.session import get_db_session

bearer_scheme = HTTPBearer(auto_error=False)

_dev_ephemeral_secret: str | None = None
_auth_rate_limiter: SlidingWindowRateLimiter | None = None


def resolve_jwt_secret(settings: Settings) -> str:
    """Resolve JWT secret safely; cache ephemeral dev secret per process."""
    global _dev_ephemeral_secret
    cleaned = (settings.jwt_secret_key or "").strip()
    if settings.app_env.lower() == "production" or cleaned:
        return validate_production_secret(cleaned, app_env=settings.app_env)
    if _dev_ephemeral_secret is None:
        _dev_ephemeral_secret = validate_production_secret("", app_env=settings.app_env)
    return _dev_ephemeral_secret


def get_auth_rate_limiter(settings: Settings) -> SlidingWindowRateLimiter:
    global _auth_rate_limiter
    if _auth_rate_limiter is None:
        _auth_rate_limiter = SlidingWindowRateLimiter(
            max_requests=settings.auth_rate_limit_requests_per_minute,
            window_seconds=60,
        )
    return _auth_rate_limiter


def enforce_auth_rate_limit(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Apply sliding-window rate limiting to authentication endpoints."""
    client_host = request.client.host if request.client else "unknown"
    key = f"auth:{client_host}:{request.url.path}"
    limiter = get_auth_rate_limiter(settings)
    if not limiter.allow(key):
        raise AppException(
            message="Too many authentication attempts. Please wait a minute and try again.",
            code="RATE_LIMITED",
            status_code=429,
        )


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified user identity and validated workspace RBAC context."""

    user_id: str
    email: str
    full_name: str
    workspace_id: str
    role: WorkspaceRole
    is_active: bool
    is_verified: bool
    token_jti: str | None = None

    @property
    def owner_id(self) -> str:
        """Canonical owner identifier bound to the verified JWT subject."""
        return self.user_id


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-Id")] = None,
) -> AuthenticatedUser:
    """Validate Bearer JWT, account status, and workspace membership."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppException(
            message="Authentication credentials were not provided.",
            code="UNAUTHORIZED",
            status_code=401,
        )

    secret = resolve_jwt_secret(settings)
    try:
        claims = decode_jwt_token(
            credentials.credentials,
            secret_key=secret,
            expected_type="access",
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            algorithm=settings.jwt_algorithm,
        )
    except ValueError as exc:
        raise AppException(
            message="Invalid or expired access token.",
            code="INVALID_TOKEN",
            status_code=401,
        ) from exc

    user_id = str(claims.get("sub") or "").strip()
    token_workspace_id = str(claims.get("ws") or "").strip()
    if not user_id or not token_workspace_id:
        raise AppException(
            message="Token payload is missing required identity claims.",
            code="INVALID_TOKEN",
            status_code=401,
        )

    requested_workspace = (x_workspace_id or "").strip() or token_workspace_id

    user_stmt = select(UserRecord).where(UserRecord.id == user_id)
    user = (await session.execute(user_stmt)).scalar_one_or_none()
    if user is None:
        raise AppException(
            message="Authenticated user account no longer exists.",
            code="UNAUTHORIZED",
            status_code=401,
        )

    if not user.is_active:
        raise AppException(
            message="This user account is disabled.",
            code="ACCOUNT_DISABLED",
            status_code=403,
        )

    member_stmt = select(WorkspaceMemberRecord).where(
        WorkspaceMemberRecord.workspace_id == requested_workspace,
        WorkspaceMemberRecord.user_id == user.id,
    )
    membership = (await session.execute(member_stmt)).scalar_one_or_none()
    if membership is None:
        raise AppException(
            message="You do not have access to the requested workspace.",
            code="WORKSPACE_ACCESS_DENIED",
            status_code=403,
        )

    try:
        role = WorkspaceRole(membership.role.lower())
    except ValueError:
        role = WorkspaceRole.VIEWER

    return AuthenticatedUser(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        workspace_id=requested_workspace,
        role=role,
        is_active=user.is_active,
        is_verified=user.is_verified,
        token_jti=claims.get("jti"),
    )


def require_permission(permission: str):
    """Return a dependency ensuring the authenticated user holds `permission`."""

    async def _check_permission(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    ) -> AuthenticatedUser:
        if not has_permission(user.role, permission):
            raise AppException(
                message=f"Insufficient permissions for this action (requires '{permission}').",
                code="FORBIDDEN",
                status_code=403,
            )
        return user

    return _check_permission


async def authenticate_websocket_user(
    *,
    token: str | None,
    requested_workspace_id: str | None,
    session: AsyncSession,
    settings: Settings,
) -> AuthenticatedUser:
    """Validate JWT and workspace membership for WebSocket connections."""
    if not token or not token.strip():
        raise AppException(
            message="WebSocket authentication token is required.",
            code="UNAUTHORIZED",
            status_code=401,
        )

    raw_token = token.strip()
    if raw_token.lower().startswith("bearer "):
        raw_token = raw_token[7:].strip()

    secret = resolve_jwt_secret(settings)
    try:
        claims = decode_jwt_token(
            raw_token,
            secret_key=secret,
            expected_type="access",
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            algorithm=settings.jwt_algorithm,
        )
    except ValueError as exc:
        raise AppException(
            message="Invalid or expired WebSocket access token.",
            code="INVALID_TOKEN",
            status_code=401,
        ) from exc

    user_id = str(claims.get("sub") or "").strip()
    token_workspace_id = str(claims.get("ws") or "").strip()
    if not user_id or not token_workspace_id:
        raise AppException(
            message="Token payload is missing required identity claims.",
            code="INVALID_TOKEN",
            status_code=401,
        )

    workspace_id = (requested_workspace_id or "").strip() or token_workspace_id

    user_stmt = select(UserRecord).where(UserRecord.id == user_id)
    user = (await session.execute(user_stmt)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AppException(
            message="User account is unavailable or disabled.",
            code="UNAUTHORIZED",
            status_code=401,
        )

    member_stmt = select(WorkspaceMemberRecord).where(
        WorkspaceMemberRecord.workspace_id == workspace_id,
        WorkspaceMemberRecord.user_id == user.id,
    )
    membership = (await session.execute(member_stmt)).scalar_one_or_none()
    if membership is None:
        raise AppException(
            message="Workspace access denied for WebSocket subscription.",
            code="WORKSPACE_ACCESS_DENIED",
            status_code=403,
        )

    try:
        role = WorkspaceRole(membership.role.lower())
    except ValueError:
        role = WorkspaceRole.VIEWER

    return AuthenticatedUser(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        workspace_id=workspace_id,
        role=role,
        is_active=user.is_active,
        is_verified=user.is_verified,
        token_jti=claims.get("jti"),
    )
