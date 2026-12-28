from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import WorkspaceRecord


class WorkspaceRepository:
    """Async repository managing workspace existence for owner-scoped operations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, workspace_id: str) -> WorkspaceRecord | None:
        stmt = select(WorkspaceRecord).where(WorkspaceRecord.id == workspace_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def ensure_workspace(self, *, workspace_id: str, owner_id: str) -> WorkspaceRecord:
        existing = await self.get_by_id(workspace_id)
        if existing is not None:
            if existing.owner_id != owner_id:
                raise PermissionError("Workspace belongs to a different owner.")
            return existing
        workspace = WorkspaceRecord(
            id=workspace_id,
            name=f"{workspace_id} workspace",
            owner_id=owner_id,
        )
        self._session.add(workspace)
        await self._session.flush()
        await self._session.refresh(workspace)
        return workspace
