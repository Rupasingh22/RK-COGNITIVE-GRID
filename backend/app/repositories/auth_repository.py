from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    RefreshTokenRecord,
    UserRecord,
    WorkspaceMemberRecord,
    WorkspaceRecord,
)


class AuthRepository:
    """Async repository for users, workspace memberships, and refresh tokens."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_user_by_email(self, email: str) -> UserRecord | None:
        stmt = select(UserRecord).where(UserRecord.email == email.strip().lower())
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_user_by_id(self, user_id: str) -> UserRecord | None:
        stmt = select(UserRecord).where(UserRecord.id == user_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create_user(
        self,
        *,
        user_id: str,
        email: str,
        full_name: str,
        hashed_password: str,
        default_workspace_id: str,
    ) -> UserRecord:
        record = UserRecord(
            id=user_id,
            email=email.strip().lower(),
            full_name=full_name.strip(),
            hashed_password=hashed_password,
            is_active=True,
            is_verified=False,
            default_workspace_id=default_workspace_id,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def create_workspace(
        self,
        *,
        workspace_id: str,
        name: str,
        owner_id: str,
    ) -> WorkspaceRecord:
        ws = WorkspaceRecord(
            id=workspace_id,
            name=name.strip(),
            owner_id=owner_id,
        )
        self._session.add(ws)
        await self._session.flush()
        return ws

    async def add_workspace_member(
        self,
        *,
        workspace_id: str,
        user_id: str,
        role: str,
    ) -> WorkspaceMemberRecord:
        member = WorkspaceMemberRecord(
            id=f"wsm_{uuid4().hex[:16]}",
            workspace_id=workspace_id,
            user_id=user_id,
            role=role,
        )
        self._session.add(member)
        await self._session.flush()
        return member

    async def get_membership(
        self,
        *,
        workspace_id: str,
        user_id: str,
    ) -> WorkspaceMemberRecord | None:
        stmt = select(WorkspaceMemberRecord).where(
            WorkspaceMemberRecord.workspace_id == workspace_id,
            WorkspaceMemberRecord.user_id == user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_user_memberships(
        self,
        user_id: str,
    ) -> list[tuple[WorkspaceMemberRecord, WorkspaceRecord]]:
        stmt = (
            select(WorkspaceMemberRecord, WorkspaceRecord)
            .join(WorkspaceRecord, WorkspaceRecord.id == WorkspaceMemberRecord.workspace_id)
            .where(WorkspaceMemberRecord.user_id == user_id)
            .order_by(WorkspaceMemberRecord.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows]

    async def list_workspace_members(
        self,
        workspace_id: str,
    ) -> list[tuple[WorkspaceMemberRecord, UserRecord]]:
        stmt = (
            select(WorkspaceMemberRecord, UserRecord)
            .join(UserRecord, UserRecord.id == WorkspaceMemberRecord.user_id)
            .where(WorkspaceMemberRecord.workspace_id == workspace_id)
            .order_by(WorkspaceMemberRecord.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows]

    async def store_refresh_token(
        self,
        *,
        jti: str,
        user_id: str,
        workspace_id: str,
        expires_at: datetime,
    ) -> RefreshTokenRecord:
        record = RefreshTokenRecord(
            id=f"rt_{uuid4().hex[:16]}",
            jti=jti,
            user_id=user_id,
            workspace_id=workspace_id,
            expires_at=expires_at,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_refresh_token_by_jti(self, jti: str) -> RefreshTokenRecord | None:
        stmt = select(RefreshTokenRecord).where(RefreshTokenRecord.jti == jti)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def revoke_refresh_token(self, jti: str) -> None:
        now = datetime.now(timezone.utc)
        stmt = (
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.jti == jti, RefreshTokenRecord.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await self._session.execute(stmt)

    async def revoke_all_user_refresh_tokens(self, user_id: str) -> None:
        now = datetime.now(timezone.utc)
        stmt = (
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.user_id == user_id, RefreshTokenRecord.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await self._session.execute(stmt)
