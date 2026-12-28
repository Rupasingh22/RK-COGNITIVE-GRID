from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.dependencies import resolve_jwt_secret
from app.core.exceptions import AppException
from app.core.security import (
    WorkspaceRole,
    create_jwt_token,
    decode_jwt_token,
    hash_password,
    verify_password,
)
from app.infrastructure.database.models import UserRecord
from app.repositories.auth_repository import AuthRepository
from app.services.audit_service import AuditService
from app.schemas.auth import (
    LoginRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
    WorkspaceMemberResponse,
    WorkspaceMembershipSummary,
)


class AuthService:
    """Enterprise authentication, JWT issuance, refresh rotation, and RBAC membership service."""

    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repo = AuthRepository(session)
        self._audit = AuditService(session)
        self._secret = resolve_jwt_secret(settings)

    async def _log_audit(
        self,
        *,
        action: str,
        workspace_id: str | None = None,
        user_id: str | None = None,
        status: str = "success",
        details: dict | None = None,
    ) -> None:
        try:
            await self._audit.record(
                action=action,
                workspace_id=workspace_id,
                user_id=user_id,
                resource_type="auth",
                resource_id=user_id,
                status=status,
                details=details,
            )
        except Exception:
            # Never block authentication flow on non-critical audit flush issues
            pass

    async def _build_user_response(
        self,
        user: UserRecord,
        *,
        active_workspace_id: str | None = None,
    ) -> UserResponse:
        memberships = await self._repo.list_user_memberships(user.id)
        summaries: list[WorkspaceMembershipSummary] = []
        active_ws = active_workspace_id or user.default_workspace_id or ""
        active_role = WorkspaceRole.VIEWER.value

        for member, ws in memberships:
            is_default = ws.id == user.default_workspace_id
            summaries.append(
                WorkspaceMembershipSummary(
                    workspace_id=ws.id,
                    workspace_name=ws.name,
                    role=member.role,
                    is_default=is_default,
                )
            )
            if ws.id == active_ws:
                active_role = member.role

        if not active_ws and summaries:
            active_ws = summaries[0].workspace_id
            active_role = summaries[0].role

        return UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_verified=user.is_verified,
            default_workspace_id=user.default_workspace_id,
            workspace_id=active_ws,
            role=active_role,
            workspaces=summaries,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        )

    async def _issue_tokens(
        self,
        *,
        user: UserRecord,
        workspace_id: str,
        role: WorkspaceRole,
    ) -> TokenResponse:
        access_delta = timedelta(minutes=self._settings.jwt_access_token_expire_minutes)
        refresh_delta = timedelta(days=self._settings.jwt_refresh_token_expire_days)

        access_token = create_jwt_token(
            subject=user.id,
            workspace_id=workspace_id,
            role=role,
            secret_key=self._secret,
            token_type="access",
            expires_delta=access_delta,
            issuer=self._settings.jwt_issuer,
            audience=self._settings.jwt_audience,
            algorithm=self._settings.jwt_algorithm,
        )
        refresh_token = create_jwt_token(
            subject=user.id,
            workspace_id=workspace_id,
            role=role,
            secret_key=self._secret,
            token_type="refresh",
            expires_delta=refresh_delta,
            issuer=self._settings.jwt_issuer,
            audience=self._settings.jwt_audience,
            algorithm=self._settings.jwt_algorithm,
        )
        refresh_claims = decode_jwt_token(
            refresh_token,
            secret_key=self._secret,
            expected_type="refresh",
            issuer=self._settings.jwt_issuer,
            audience=self._settings.jwt_audience,
            algorithm=self._settings.jwt_algorithm,
        )
        expires_at = datetime.fromtimestamp(int(refresh_claims["exp"]), tz=timezone.utc)
        await self._repo.store_refresh_token(
            jti=str(refresh_claims["jti"]),
            user_id=user.id,
            workspace_id=workspace_id,
            expires_at=expires_at,
        )
        user_resp = await self._build_user_response(user, active_workspace_id=workspace_id)
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=int(access_delta.total_seconds()),
            user=user_resp,
        )

    async def register(self, payload: RegisterRequest) -> TokenResponse:
        existing = await self._repo.get_user_by_email(payload.email)
        if existing is not None:
            raise AppException(
                message="An account with this email address already exists.",
                code="EMAIL_ALREADY_EXISTS",
                status_code=409,
            )

        user_id = f"usr_{uuid4().hex[:16]}"
        workspace_id = f"ws_{uuid4().hex[:12]}"
        workspace_name = (payload.workspace_name or "").strip() or f"{payload.full_name}'s Workspace"

        await self._repo.create_workspace(
            workspace_id=workspace_id,
            name=workspace_name,
            owner_id=user_id,
        )
        hashed = hash_password(payload.password)
        user = await self._repo.create_user(
            user_id=user_id,
            email=payload.email,
            full_name=payload.full_name,
            hashed_password=hashed,
            default_workspace_id=workspace_id,
        )
        await self._repo.add_workspace_member(
            workspace_id=workspace_id,
            user_id=user_id,
            role=WorkspaceRole.OWNER.value,
        )
        user.last_login_at = datetime.now(timezone.utc)
        await self._session.flush()
        response = await self._issue_tokens(
            user=user,
            workspace_id=workspace_id,
            role=WorkspaceRole.OWNER,
        )
        await self._log_audit(
            action="auth.register",
            workspace_id=workspace_id,
            user_id=user_id,
            details={"email": payload.email, "role": WorkspaceRole.OWNER.value},
        )
        await self._session.commit()
        return response

    async def login(self, payload: LoginRequest) -> TokenResponse:
        user = await self._repo.get_user_by_email(payload.email)
        if user is None or not verify_password(payload.password, user.hashed_password):
            raise AppException(
                message="Invalid email or password.",
                code="INVALID_CREDENTIALS",
                status_code=401,
            )

        if not user.is_active:
            raise AppException(
                message="This user account is disabled.",
                code="ACCOUNT_DISABLED",
                status_code=403,
            )

        memberships = await self._repo.list_user_memberships(user.id)
        if not memberships:
            workspace_id = user.default_workspace_id or f"ws_{uuid4().hex[:12]}"
            await self._repo.create_workspace(
                workspace_id=workspace_id,
                name=f"{user.full_name}'s Workspace",
                owner_id=user.id,
            )
            await self._repo.add_workspace_member(
                workspace_id=workspace_id,
                user_id=user.id,
                role=WorkspaceRole.OWNER.value,
            )
            user.default_workspace_id = workspace_id
            role = WorkspaceRole.OWNER
        else:
            selected = next(
                ((m, ws) for m, ws in memberships if ws.id == user.default_workspace_id),
                memberships[0],
            )
            workspace_id = selected[1].id
            try:
                role = WorkspaceRole(selected[0].role.lower())
            except ValueError:
                role = WorkspaceRole.VIEWER

        user.last_login_at = datetime.now(timezone.utc)
        response = await self._issue_tokens(
            user=user,
            workspace_id=workspace_id,
            role=role,
        )
        await self._log_audit(
            action="auth.login",
            workspace_id=workspace_id,
            user_id=user.id,
            details={"role": role.value},
        )
        await self._session.commit()
        return response

    async def refresh(self, refresh_token: str) -> TokenResponse:
        try:
            claims = decode_jwt_token(
                refresh_token,
                secret_key=self._secret,
                expected_type="refresh",
                issuer=self._settings.jwt_issuer,
                audience=self._settings.jwt_audience,
                algorithm=self._settings.jwt_algorithm,
            )
        except ValueError as exc:
            raise AppException(
                message="Invalid or expired refresh token.",
                code="INVALID_REFRESH_TOKEN",
                status_code=401,
            ) from exc

        jti = str(claims.get("jti") or "").strip()
        user_id = str(claims.get("sub") or "").strip()
        workspace_id = str(claims.get("ws") or "").strip()
        if not jti or not user_id or not workspace_id:
            raise AppException(
                message="Invalid refresh token payload.",
                code="INVALID_REFRESH_TOKEN",
                status_code=401,
            )

        stored = await self._repo.get_refresh_token_by_jti(jti)
        if stored is None or stored.revoked_at is not None or stored.user_id != user_id:
            raise AppException(
                message="Refresh token has been revoked or is no longer valid.",
                code="TOKEN_REVOKED",
                status_code=401,
            )

        now = datetime.now(timezone.utc)
        expires_at = stored.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            raise AppException(
                message="Refresh token has expired.",
                code="TOKEN_EXPIRED",
                status_code=401,
            )

        user = await self._repo.get_user_by_id(user_id)
        if user is None or not user.is_active:
            raise AppException(
                message="User account is unavailable or disabled.",
                code="ACCOUNT_DISABLED",
                status_code=403,
            )

        membership = await self._repo.get_membership(workspace_id=workspace_id, user_id=user.id)
        if membership is None:
            raise AppException(
                message="Workspace membership is no longer valid.",
                code="WORKSPACE_ACCESS_DENIED",
                status_code=403,
            )

        # Rotate refresh token: revoke old token before issuing new pair
        await self._repo.revoke_refresh_token(jti)
        try:
            role = WorkspaceRole(membership.role.lower())
        except ValueError:
            role = WorkspaceRole.VIEWER

        response = await self._issue_tokens(
            user=user,
            workspace_id=workspace_id,
            role=role,
        )
        await self._log_audit(
            action="auth.login",
            workspace_id=workspace_id,
            user_id=user.id,
            details={"role": role.value},
        )
        await self._session.commit()
        return response

    async def logout(self, *, user_id: str, refresh_token: str | None) -> None:
        if refresh_token:
            try:
                claims = decode_jwt_token(
                    refresh_token,
                    secret_key=self._secret,
                    expected_type="refresh",
                    issuer=self._settings.jwt_issuer,
                    audience=self._settings.jwt_audience,
                    algorithm=self._settings.jwt_algorithm,
                )
                jti = str(claims.get("jti") or "").strip()
                if jti and str(claims.get("sub") or "") == user_id:
                    await self._repo.revoke_refresh_token(jti)
            except ValueError:
                pass
        else:
            await self._repo.revoke_all_user_refresh_tokens(user_id)
        await self._log_audit(action="auth.logout", user_id=user_id)
        await self._session.commit()

    async def get_profile(self, *, user_id: str, workspace_id: str) -> UserResponse:
        user = await self._repo.get_user_by_id(user_id)
        if user is None:
            raise AppException(message="User not found.", code="NOT_FOUND", status_code=404)
        return await self._build_user_response(user, active_workspace_id=workspace_id)

    async def update_profile(
        self,
        *,
        user_id: str,
        workspace_id: str,
        payload: ProfileUpdateRequest,
    ) -> UserResponse:
        user = await self._repo.get_user_by_id(user_id)
        if user is None:
            raise AppException(message="User not found.", code="NOT_FOUND", status_code=404)

        if payload.full_name is not None:
            user.full_name = payload.full_name
        if payload.default_workspace_id is not None:
            membership = await self._repo.get_membership(
                workspace_id=payload.default_workspace_id,
                user_id=user.id,
            )
            if membership is None:
                raise AppException(
                    message="You are not a member of the specified workspace.",
                    code="WORKSPACE_ACCESS_DENIED",
                    status_code=403,
                )
            user.default_workspace_id = payload.default_workspace_id
            workspace_id = payload.default_workspace_id

        await self._session.commit()
        await self._session.refresh(user)
        return await self._build_user_response(user, active_workspace_id=workspace_id)

    async def change_password(
        self,
        *,
        user_id: str,
        payload: PasswordChangeRequest,
    ) -> None:
        user = await self._repo.get_user_by_id(user_id)
        if user is None:
            raise AppException(message="User not found.", code="NOT_FOUND", status_code=404)
        if not verify_password(payload.current_password, user.hashed_password):
            raise AppException(
                message="Current password is incorrect.",
                code="INVALID_PASSWORD",
                status_code=400,
            )
        user.hashed_password = hash_password(payload.new_password)
        # Revoke all existing refresh tokens so compromised sessions are invalidated
        await self._repo.revoke_all_user_refresh_tokens(user.id)
        await self._log_audit(action="auth.password_changed", user_id=user.id)
        await self._session.commit()

    async def list_workspace_members(self, workspace_id: str) -> list[WorkspaceMemberResponse]:
        rows = await self._repo.list_workspace_members(workspace_id)
        return [
            WorkspaceMemberResponse(
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=member.role,
                created_at=member.created_at,
            )
            for member, user in rows
        ]
