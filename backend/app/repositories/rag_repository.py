from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    RagConversationRecord,
    RagExecutionRecord,
    RagMessageRecord,
)


class RagRepository:
    """Owner/workspace-isolated PostgreSQL repository for Phase 9 RAG entities."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    # --- Conversations ---
    async def add_conversation(self, conv: RagConversationRecord) -> RagConversationRecord:
        self._session.add(conv)
        await self._session.flush()
        await self._session.refresh(conv)
        return conv

    async def get_conversation(self, conversation_id: str) -> RagConversationRecord | None:
        stmt = select(RagConversationRecord).where(
            RagConversationRecord.id == conversation_id,
            RagConversationRecord.owner_id == self._owner_id,
            RagConversationRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_conversations(self, *, limit: int = 50, offset: int = 0) -> list[RagConversationRecord]:
        stmt = (
            select(RagConversationRecord)
            .where(
                RagConversationRecord.owner_id == self._owner_id,
                RagConversationRecord.workspace_id == self._workspace_id,
            )
            .order_by(RagConversationRecord.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def delete_conversation(self, conversation_id: str) -> bool:
        stmt = delete(RagConversationRecord).where(
            RagConversationRecord.id == conversation_id,
            RagConversationRecord.owner_id == self._owner_id,
            RagConversationRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return (result.rowcount or 0) > 0

    # --- Messages ---
    async def add_message(self, msg: RagMessageRecord) -> RagMessageRecord:
        self._session.add(msg)
        await self._session.flush()
        await self._session.refresh(msg)
        return msg

    async def list_messages(self, conversation_id: str, *, limit: int = 50) -> list[RagMessageRecord]:
        stmt = (
            select(RagMessageRecord)
            .where(
                RagMessageRecord.conversation_id == conversation_id,
                RagMessageRecord.owner_id == self._owner_id,
                RagMessageRecord.workspace_id == self._workspace_id,
            )
            .order_by(RagMessageRecord.created_at.asc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    # --- Executions ---
    async def add_execution(self, rec: RagExecutionRecord) -> RagExecutionRecord:
        self._session.add(rec)
        await self._session.flush()
        await self._session.refresh(rec)
        return rec

    async def get_execution(self, execution_id: str) -> RagExecutionRecord | None:
        stmt = select(RagExecutionRecord).where(
            RagExecutionRecord.id == execution_id,
            RagExecutionRecord.owner_id == self._owner_id,
            RagExecutionRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    # --- Analytics ---
    async def get_analytics_aggregates(self) -> dict:
        total_stmt = select(func.count(RagExecutionRecord.id)).where(
            RagExecutionRecord.owner_id == self._owner_id,
            RagExecutionRecord.workspace_id == self._workspace_id,
        )
        total = int((await self._session.execute(total_stmt)).scalar_one() or 0)

        avg_ret = (
            await self._session.execute(
                select(func.avg(RagExecutionRecord.retrieval_duration_ms)).where(
                    RagExecutionRecord.owner_id == self._owner_id,
                    RagExecutionRecord.workspace_id == self._workspace_id,
                )
            )
        ).scalar_one()
        avg_gen = (
            await self._session.execute(
                select(func.avg(RagExecutionRecord.generation_duration_ms)).where(
                    RagExecutionRecord.owner_id == self._owner_id,
                    RagExecutionRecord.workspace_id == self._workspace_id,
                )
            )
        ).scalar_one()
        total_cites = int(
            (
                await self._session.execute(
                    select(func.coalesce(func.sum(RagExecutionRecord.citation_count), 0)).where(
                        RagExecutionRecord.owner_id == self._owner_id,
                        RagExecutionRecord.workspace_id == self._workspace_id,
                    )
                )
            ).scalar_one()
            or 0
        )
        status_rows = (
            await self._session.execute(
                select(RagExecutionRecord.answer_status, func.count(RagExecutionRecord.id))
                .where(
                    RagExecutionRecord.owner_id == self._owner_id,
                    RagExecutionRecord.workspace_id == self._workspace_id,
                )
                .group_by(RagExecutionRecord.answer_status)
            )
        ).all()
        strat_rows = (
            await self._session.execute(
                select(RagExecutionRecord.retrieval_strategy, func.count(RagExecutionRecord.id))
                .where(
                    RagExecutionRecord.owner_id == self._owner_id,
                    RagExecutionRecord.workspace_id == self._workspace_id,
                )
                .group_by(RagExecutionRecord.retrieval_strategy)
            )
        ).all()
        by_status = {str(r[0]): int(r[1]) for r in status_rows}
        by_strategy = {str(r[0]): int(r[1]) for r in strat_rows}
        return {
            "total_executions": total,
            "avg_retrieval_duration_ms": round(float(avg_ret), 2) if avg_ret is not None else None,
            "avg_generation_duration_ms": round(float(avg_gen), 2) if avg_gen is not None else None,
            "total_citations": total_cites,
            "provider_failures": by_status.get("failed", 0) + by_status.get("provider_unavailable", 0),
            "executions_by_status": by_status,
            "retrieval_strategy_distribution": by_strategy,
        }
