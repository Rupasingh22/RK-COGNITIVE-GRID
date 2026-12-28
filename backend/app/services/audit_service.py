from typing import Any
from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import AuditLogRecord


REDACTED_KEYS = frozenset({"password", "hashed_password", "access_token", "refresh_token", "secret", "api_key", "token"})


def _sanitize_details(details: dict[str, Any] | None) -> dict[str, Any]:
    if not details:
        return {}
    cleaned: dict[str, Any] = {}
    for k, v in details.items():
        if k.lower() in REDACTED_KEYS:
            cleaned[k] = "[REDACTED]"
        else:
            cleaned[k] = v
    return cleaned


class AuditService:
    """Records and queries immutable workspace security audit events."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        *,
        action: str,
        workspace_id: str | None = None,
        user_id: str | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        status: str = "success",
        details: dict[str, Any] | None = None,
    ) -> AuditLogRecord:
        entry = AuditLogRecord(
            id=f"aud_{uuid4().hex[:16]}",
            workspace_id=workspace_id,
            user_id=user_id,
            action=action.strip(),
            resource_type=resource_type,
            resource_id=resource_id,
            status=status,
            detail_json=_sanitize_details(details),
        )
        self._session.add(entry)
        await self._session.flush()
        return entry

    async def list_workspace_logs(
        self,
        *,
        workspace_id: str,
        action: str | None = None,
        limit: int = 50,
    ) -> list[AuditLogRecord]:
        stmt = (
            select(AuditLogRecord)
            .where(AuditLogRecord.workspace_id == workspace_id)
            .order_by(desc(AuditLogRecord.created_at))
            .limit(max(1, min(limit, 200)))
        )
        if action:
            stmt = stmt.where(AuditLogRecord.action == action.strip())
        rows = (await self._session.execute(stmt)).scalars().all()
        return list(rows)
