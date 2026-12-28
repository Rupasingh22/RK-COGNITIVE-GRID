from collections import Counter
from typing import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    DocumentRecord,
    KnowledgeEntityMergeRecord,
    KnowledgeEntityRecord,
    KnowledgeGraphJobRecord,
    KnowledgeRelationshipRecord,
)


class KnowledgeGraphRepository:
    """Owner/workspace-isolated PostgreSQL repository for Phase 7 Knowledge Graph metadata."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    # --- Jobs ---
    async def add_job(self, job: KnowledgeGraphJobRecord) -> KnowledgeGraphJobRecord:
        self._session.add(job)
        await self._session.flush()
        await self._session.refresh(job)
        return job

    async def get_job(self, job_id: str) -> KnowledgeGraphJobRecord | None:
        stmt = select(KnowledgeGraphJobRecord).where(
            KnowledgeGraphJobRecord.id == job_id,
            KnowledgeGraphJobRecord.owner_id == self._owner_id,
            KnowledgeGraphJobRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_jobs(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        document_id: str | None = None,
    ) -> list[KnowledgeGraphJobRecord]:
        stmt = select(KnowledgeGraphJobRecord).where(
            KnowledgeGraphJobRecord.owner_id == self._owner_id,
            KnowledgeGraphJobRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(KnowledgeGraphJobRecord.status == status)
        if document_id:
            stmt = stmt.where(KnowledgeGraphJobRecord.document_id == document_id)
        stmt = stmt.order_by(KnowledgeGraphJobRecord.created_at.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_jobs(
        self,
        *,
        status: str | None = None,
        document_id: str | None = None,
    ) -> int:
        stmt = select(func.count(KnowledgeGraphJobRecord.id)).where(
            KnowledgeGraphJobRecord.owner_id == self._owner_id,
            KnowledgeGraphJobRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(KnowledgeGraphJobRecord.status == status)
        if document_id:
            stmt = stmt.where(KnowledgeGraphJobRecord.document_id == document_id)
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    # --- Entities ---
    async def add_entity(self, entity: KnowledgeEntityRecord) -> KnowledgeEntityRecord:
        self._session.add(entity)
        await self._session.flush()
        await self._session.refresh(entity)
        return entity

    async def get_entity(self, entity_id: str) -> KnowledgeEntityRecord | None:
        stmt = select(KnowledgeEntityRecord).where(
            KnowledgeEntityRecord.id == entity_id,
            KnowledgeEntityRecord.owner_id == self._owner_id,
            KnowledgeEntityRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_active_entities(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        entity_type: str | None = None,
        query: str | None = None,
    ) -> list[KnowledgeEntityRecord]:
        stmt = select(KnowledgeEntityRecord).where(
            KnowledgeEntityRecord.owner_id == self._owner_id,
            KnowledgeEntityRecord.workspace_id == self._workspace_id,
            KnowledgeEntityRecord.status == "active",
        )
        if entity_type:
            stmt = stmt.where(KnowledgeEntityRecord.entity_type == entity_type)
        if query:
            pattern = f"%{query.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(KnowledgeEntityRecord.canonical_name).like(pattern),
                    func.lower(KnowledgeEntityRecord.normalized_name).like(pattern),
                )
            )
        stmt = (
            stmt.order_by(KnowledgeEntityRecord.degree.desc(), KnowledgeEntityRecord.mention_count.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_active_entities(
        self,
        *,
        entity_type: str | None = None,
        query: str | None = None,
    ) -> int:
        stmt = select(func.count(KnowledgeEntityRecord.id)).where(
            KnowledgeEntityRecord.owner_id == self._owner_id,
            KnowledgeEntityRecord.workspace_id == self._workspace_id,
            KnowledgeEntityRecord.status == "active",
        )
        if entity_type:
            stmt = stmt.where(KnowledgeEntityRecord.entity_type == entity_type)
        if query:
            pattern = f"%{query.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(KnowledgeEntityRecord.canonical_name).like(pattern),
                    func.lower(KnowledgeEntityRecord.normalized_name).like(pattern),
                )
            )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    # --- Relationships ---
    async def add_relationship(self, rel: KnowledgeRelationshipRecord) -> KnowledgeRelationshipRecord:
        self._session.add(rel)
        await self._session.flush()
        await self._session.refresh(rel)
        return rel

    async def get_relationship(self, relationship_id: str) -> KnowledgeRelationshipRecord | None:
        stmt = select(KnowledgeRelationshipRecord).where(
            KnowledgeRelationshipRecord.id == relationship_id,
            KnowledgeRelationshipRecord.owner_id == self._owner_id,
            KnowledgeRelationshipRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_relationship(
        self,
        *,
        source_entity_id: str,
        target_entity_id: str,
        relation_type: str,
    ) -> KnowledgeRelationshipRecord | None:
        stmt = select(KnowledgeRelationshipRecord).where(
            KnowledgeRelationshipRecord.owner_id == self._owner_id,
            KnowledgeRelationshipRecord.workspace_id == self._workspace_id,
            KnowledgeRelationshipRecord.source_entity_id == source_entity_id,
            KnowledgeRelationshipRecord.target_entity_id == target_entity_id,
            KnowledgeRelationshipRecord.relation_type == relation_type,
            KnowledgeRelationshipRecord.status == "active",
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_relationships(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        relation_type: str | None = None,
        entity_id: str | None = None,
        min_confidence: int | None = None,
    ) -> list[KnowledgeRelationshipRecord]:
        stmt = select(KnowledgeRelationshipRecord).where(
            KnowledgeRelationshipRecord.owner_id == self._owner_id,
            KnowledgeRelationshipRecord.workspace_id == self._workspace_id,
            KnowledgeRelationshipRecord.status == "active",
        )
        if relation_type:
            stmt = stmt.where(KnowledgeRelationshipRecord.relation_type == relation_type.upper())
        if entity_id:
            stmt = stmt.where(
                or_(
                    KnowledgeRelationshipRecord.source_entity_id == entity_id,
                    KnowledgeRelationshipRecord.target_entity_id == entity_id,
                )
            )
        if min_confidence is not None:
            stmt = stmt.where(KnowledgeRelationshipRecord.confidence >= int(min_confidence))
        stmt = stmt.order_by(KnowledgeRelationshipRecord.confidence.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count_relationships(
        self,
        *,
        relation_type: str | None = None,
        entity_id: str | None = None,
        min_confidence: int | None = None,
    ) -> int:
        stmt = select(func.count(KnowledgeRelationshipRecord.id)).where(
            KnowledgeRelationshipRecord.owner_id == self._owner_id,
            KnowledgeRelationshipRecord.workspace_id == self._workspace_id,
            KnowledgeRelationshipRecord.status == "active",
        )
        if relation_type:
            stmt = stmt.where(KnowledgeRelationshipRecord.relation_type == relation_type.upper())
        if entity_id:
            stmt = stmt.where(
                or_(
                    KnowledgeRelationshipRecord.source_entity_id == entity_id,
                    KnowledgeRelationshipRecord.target_entity_id == entity_id,
                )
            )
        if min_confidence is not None:
            stmt = stmt.where(KnowledgeRelationshipRecord.confidence >= int(min_confidence))
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    # --- Merges ---
    async def add_merge(self, merge: KnowledgeEntityMergeRecord) -> KnowledgeEntityMergeRecord:
        self._session.add(merge)
        await self._session.flush()
        await self._session.refresh(merge)
        return merge

    async def list_merges(self, *, limit: int = 50, offset: int = 0) -> list[KnowledgeEntityMergeRecord]:
        stmt = (
            select(KnowledgeEntityMergeRecord)
            .where(
                KnowledgeEntityMergeRecord.owner_id == self._owner_id,
                KnowledgeEntityMergeRecord.workspace_id == self._workspace_id,
            )
            .order_by(KnowledgeEntityMergeRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    # --- Analytics helpers ---
    async def recompute_entity_degrees(self) -> None:
        entities = await self.list_active_entities(limit=5000)
        rels = await self.list_relationships(limit=10000)
        counts: Counter[str] = Counter()
        for r in rels:
            counts[r.source_entity_id] += 1
            counts[r.target_entity_id] += 1
        for ent in entities:
            ent.degree = counts.get(ent.id, 0)
        await self._session.flush()

    async def count_entities_by_type(self) -> dict[str, int]:
        stmt = (
            select(KnowledgeEntityRecord.entity_type, func.count(KnowledgeEntityRecord.id))
            .where(
                KnowledgeEntityRecord.owner_id == self._owner_id,
                KnowledgeEntityRecord.workspace_id == self._workspace_id,
                KnowledgeEntityRecord.status == "active",
            )
            .group_by(KnowledgeEntityRecord.entity_type)
        )
        result = await self._session.execute(stmt)
        return {str(row[0]): int(row[1]) for row in result.all()}

    async def count_relationships_by_type(self) -> dict[str, int]:
        stmt = (
            select(KnowledgeRelationshipRecord.relation_type, func.count(KnowledgeRelationshipRecord.id))
            .where(
                KnowledgeRelationshipRecord.owner_id == self._owner_id,
                KnowledgeRelationshipRecord.workspace_id == self._workspace_id,
                KnowledgeRelationshipRecord.status == "active",
            )
            .group_by(KnowledgeRelationshipRecord.relation_type)
        )
        result = await self._session.execute(stmt)
        return {str(row[0]): int(row[1]) for row in result.all()}

    async def count_jobs_by_status(self) -> dict[str, int]:
        stmt = (
            select(KnowledgeGraphJobRecord.status, func.count(KnowledgeGraphJobRecord.id))
            .where(
                KnowledgeGraphJobRecord.owner_id == self._owner_id,
                KnowledgeGraphJobRecord.workspace_id == self._workspace_id,
            )
            .group_by(KnowledgeGraphJobRecord.status)
        )
        result = await self._session.execute(stmt)
        return {str(row[0]): int(row[1]) for row in result.all()}

    async def count_total_documents(self) -> int:
        stmt = select(func.count(DocumentRecord.id)).where(
            DocumentRecord.owner_id == self._owner_id,
            DocumentRecord.workspace_id == self._workspace_id,
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def list_entities_for_document(self, document_id: str) -> Sequence[KnowledgeEntityRecord]:
        entities = await self.list_active_entities(limit=2000)
        return [e for e in entities if document_id in (e.source_doc_ids_json or [])]
