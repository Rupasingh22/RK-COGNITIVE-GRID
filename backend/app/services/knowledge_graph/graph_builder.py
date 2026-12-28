from datetime import datetime, timezone
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.infrastructure.database.models import (
    KnowledgeEntityRecord,
    KnowledgeGraphJobRecord,
    KnowledgeRelationshipRecord,
)
from app.infrastructure.database.neo4j_store import Neo4jGraphStore
from app.repositories.document_repository import DocumentRepository
from app.repositories.knowledge_graph_repository import KnowledgeGraphRepository
from app.repositories.processing_repository import ProcessingRepository
from app.services.knowledge_graph.entity_extractor import (
    EntityExtractorStrategy,
    RuleBasedEntityExtractor,
)
from app.services.knowledge_graph.entity_resolver import (
    EntityResolver,
    normalize_entity_name,
)
from app.services.knowledge_graph.models import AmbiguousMatch, TextUnit
from app.services.knowledge_graph.relationship_extractor import (
    RelationshipExtractorStrategy,
    RuleBasedRelationshipExtractor,
)

logger = get_logger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _merge_unique(existing: list[str] | None, additions: list[str]) -> list[str]:
    result = list(existing or [])
    seen = set(result)
    for item in additions:
        if item and item not in seen:
            result.append(item)
            seen.add(item)
    return result


class KnowledgeGraphBuilder:
    """Orchestrates idempotent Phase 7 graph construction with PostgreSQL + Neo4j sync."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        owner_id: str,
        workspace_id: str,
        neo4j_store: Neo4jGraphStore | None = None,
        entity_extractor: EntityExtractorStrategy | None = None,
        relationship_extractor: RelationshipExtractorStrategy | None = None,
        resolver: EntityResolver | None = None,
    ) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id
        self._neo4j = neo4j_store
        self._entity_extractor = entity_extractor or RuleBasedEntityExtractor()
        self._relationship_extractor = relationship_extractor or RuleBasedRelationshipExtractor()
        self._resolver = resolver or EntityResolver()
        self._docs = DocumentRepository(session, owner_id=owner_id, workspace_id=workspace_id)
        self._proc = ProcessingRepository(session, owner_id=owner_id, workspace_id=workspace_id)
        self._kg = KnowledgeGraphRepository(session, owner_id=owner_id, workspace_id=workspace_id)

    async def build_for_document(
        self,
        document_id: str,
        *,
        job_id: str | None = None,
        rebuild: bool = False,
    ) -> KnowledgeGraphJobRecord:
        t0 = time.monotonic()
        now = _utc_now()

        job: KnowledgeGraphJobRecord | None = None
        if job_id:
            job = await self._kg.get_job(job_id)
        if job is None:
            job = KnowledgeGraphJobRecord(
                id=job_id or f"kgjob_{uuid4().hex}",
                document_id=document_id,
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                status="running",
                stage="loading_document",
                started_at=now,
            )
            await self._kg.add_job(job)
        else:
            job.status = "running"
            job.stage = "loading_document"
            job.started_at = job.started_at or now
            job.error_message = None
        await self._session.flush()

        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            job.status = "failed"
            job.stage = "document_missing"
            job.error_message = f"Document '{document_id}' not found in workspace."
            job.completed_at = _utc_now()
            job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
            await self._session.commit()
            return job

        chunks = await self._proc.list_chunks(document_id, limit=500, offset=0)
        units: list[TextUnit] = []
        for chk in chunks:
            units.append(
                TextUnit(
                    document_id=document_id,
                    text=chk.content_text or "",
                    chunk_id=chk.id,
                    section_ids=list(chk.section_ids_json or []),
                    page_number=chk.page_number,
                    sheet_name=chk.sheet_name,
                    row_start=chk.row_start,
                    row_end=chk.row_end,
                    heading=chk.heading,
                )
            )

        if not units:
            # Fallback to document sections if chunks were not generated
            sections = await self._proc.list_sections(document_id)
            for sec in sections:
                units.append(
                    TextUnit(
                        document_id=document_id,
                        text=sec.content_text or "",
                        chunk_id=None,
                        section_ids=[sec.id],
                        page_number=sec.page_number,
                        sheet_name=sec.sheet_name,
                        row_start=sec.row_start,
                        row_end=sec.row_end,
                        heading=sec.heading,
                    )
                )

        # Stage: Entity & relationship extraction + resolution
        job.stage = "extracting"
        await self._session.flush()

        existing_entities = list(await self._kg.list_active_entities(limit=2000))
        entity_map_by_id: dict[str, KnowledgeEntityRecord] = {e.id: e for e in existing_entities}
        canonical_to_record: dict[str, KnowledgeEntityRecord] = {}
        doc_entities_touched: dict[str, KnowledgeEntityRecord] = {}
        doc_chunk_mentions: list[tuple[str | None, str]] = []
        ambiguous_matches: list[AmbiguousMatch] = []
        merged_count = 0
        rels_persisted: dict[str, KnowledgeRelationshipRecord] = {}

        for unit in units:
            extracted_ents = self._entity_extractor.extract(unit)
            unit_resolved: dict[str, KnowledgeEntityRecord] = {}

            for ext in extracted_ents:
                matched, amb = self._resolver.resolve(ext, entity_map_by_id.values())
                ambiguous_matches.extend(amb)

                if matched is not None:
                    merged_count += 1
                    matched.aliases_json = _merge_unique(matched.aliases_json, [ext.mention, *ext.aliases])
                    matched.source_doc_ids_json = _merge_unique(matched.source_doc_ids_json, [document_id])
                    if unit.chunk_id:
                        matched.source_chunk_ids_json = _merge_unique(
                            matched.source_chunk_ids_json, [unit.chunk_id]
                        )
                    matched.mention_count = (matched.mention_count or 0) + 1
                    if not matched.description and ext.description:
                        matched.description = ext.description
                    record = matched
                else:
                    new_id = f"ent_{uuid4().hex}"
                    norm = normalize_entity_name(ext.canonical_name)
                    record = KnowledgeEntityRecord(
                        id=new_id,
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        canonical_name=ext.canonical_name,
                        normalized_name=norm,
                        entity_type=ext.entity_type,
                        description=ext.description,
                        aliases_json=_merge_unique([], [ext.mention, *ext.aliases]),
                        source_doc_ids_json=[document_id],
                        source_chunk_ids_json=[unit.chunk_id] if unit.chunk_id else [],
                        mention_count=1,
                        degree=0,
                        status="active",
                    )
                    await self._kg.add_entity(record)
                    entity_map_by_id[record.id] = record

                canonical_to_record[ext.canonical_name.lower()] = record
                unit_resolved[ext.canonical_name.lower()] = record
                doc_entities_touched[record.id] = record
                doc_chunk_mentions.append((unit.chunk_id, record.id))

            # Relationship extraction per unit
            extracted_rels = self._relationship_extractor.extract(unit, extracted_ents)
            for rel in extracted_rels:
                src_rec = unit_resolved.get(rel.source_canonical.lower()) or canonical_to_record.get(
                    rel.source_canonical.lower()
                )
                tgt_rec = unit_resolved.get(rel.target_canonical.lower()) or canonical_to_record.get(
                    rel.target_canonical.lower()
                )
                if src_rec is None or tgt_rec is None or src_rec.id == tgt_rec.id:
                    continue

                ev_dict = rel.evidence.to_dict() if rel.evidence else {"document_id": document_id}
                existing_rel = await self._kg.find_relationship(
                    source_entity_id=src_rec.id,
                    target_entity_id=tgt_rec.id,
                    relation_type=rel.relation_type,
                )
                if existing_rel is not None:
                    ev_list = list(existing_rel.evidence_json or [])
                    if not any(
                        e.get("document_id") == ev_dict.get("document_id")
                        and e.get("chunk_id") == ev_dict.get("chunk_id")
                        for e in ev_list
                    ):
                        ev_list.append(ev_dict)
                        existing_rel.evidence_json = ev_list
                        existing_rel.evidence_count = len(ev_list)
                        existing_rel.confidence = max(int(existing_rel.confidence), int(rel.confidence))
                    rels_persisted[existing_rel.id] = existing_rel
                else:
                    rel_rec = KnowledgeRelationshipRecord(
                        id=f"rel_{uuid4().hex}",
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        source_entity_id=src_rec.id,
                        target_entity_id=tgt_rec.id,
                        relation_type=rel.relation_type,
                        confidence=int(rel.confidence),
                        evidence_count=1,
                        evidence_json=[ev_dict],
                        status="active",
                    )
                    await self._kg.add_relationship(rel_rec)
                    rels_persisted[rel_rec.id] = rel_rec

        # Refresh entity degree estimates in PostgreSQL
        await self._kg.recompute_entity_degrees()

        job.entity_count = len(doc_entities_touched)
        job.relationship_count = len(rels_persisted)
        job.merged_entity_count = merged_count
        job.ambiguous_candidates_json = [a.to_dict() for a in ambiguous_matches[:50]]
        job.stage = "syncing_neo4j"
        await self._session.commit()

        # Stage: Sync authoritative graph data to Neo4j (safe partial failure handling)
        neo4j_synced = False
        sync_error: str | None = None
        if self._neo4j is not None:
            try:
                await self._neo4j.ensure_schema()
                if rebuild:
                    await self._neo4j.delete_document_provenance(
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        document_id=document_id,
                    )
                await self._neo4j.upsert_document_node(
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    document_id=document_id,
                    filename=doc.filename,
                    file_format=doc.file_format,
                    title=doc.filename,
                )
                for chk in chunks:
                    await self._neo4j.upsert_chunk_node(
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        document_id=document_id,
                        chunk_id=chk.id,
                        chunk_index=chk.chunk_index,
                        page_number=chk.page_number,
                        sheet_name=chk.sheet_name,
                        heading=chk.heading,
                    )
                for ent in doc_entities_touched.values():
                    await self._neo4j.upsert_entity(
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        entity_id=ent.id,
                        label=ent.canonical_name,
                        properties={
                            "canonical_name": ent.canonical_name,
                            "normalized_name": ent.normalized_name,
                            "entity_type": ent.entity_type,
                            "description": ent.description or "",
                            "aliases": list(ent.aliases_json or []),
                            "source_doc_ids": list(ent.source_doc_ids_json or []),
                            "mention_count": int(ent.mention_count or 1),
                            "status": ent.status,
                        },
                    )
                seen_mentions: set[tuple[str | None, str]] = set()
                for chk_id, ent_id in doc_chunk_mentions:
                    key = (chk_id, ent_id)
                    if key in seen_mentions:
                        continue
                    seen_mentions.add(key)
                    await self._neo4j.link_document_mention(
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        document_id=document_id,
                        chunk_id=chk_id,
                        entity_id=ent_id,
                    )
                for rel in rels_persisted.values():
                    src_docs = list(
                        {
                            str(ev.get("document_id"))
                            for ev in (rel.evidence_json or [])
                            if ev.get("document_id")
                        }
                    )
                    await self._neo4j.link_entities(
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        source_id=rel.source_entity_id,
                        target_id=rel.target_entity_id,
                        relation_type=rel.relation_type,
                        relationship_id=rel.id,
                        confidence=int(rel.confidence),
                        evidence_count=int(rel.evidence_count),
                        source_doc_ids=src_docs,
                    )
                neo4j_synced = True
            except Exception as exc:
                sync_error = f"Neo4j sync deferred ({type(exc).__name__}); PostgreSQL metadata saved."
                logger.warning("Neo4j sync failed for doc %s: %s", document_id, type(exc).__name__)

        job.neo4j_synced = neo4j_synced
        job.status = "completed" if (neo4j_synced or self._neo4j is None) else "completed_unsynced"
        job.stage = "completed" if job.status == "completed" else "neo4j_sync_pending"
        job.error_message = sync_error
        job.completed_at = _utc_now()
        job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
        await self._session.commit()
        await self._session.refresh(job)
        return job

    async def sync_workspace_to_neo4j(self) -> dict[str, Any]:
        """Reconcile all active PostgreSQL entities and relationships into Neo4j."""
        if self._neo4j is None:
            return {"synced": False, "entities_synced": 0, "relationships_synced": 0, "reason": "Neo4j not configured"}

        entities = await self._kg.list_active_entities(limit=5000)
        rels = await self._kg.list_relationships(limit=10000)
        await self._neo4j.ensure_schema()

        for ent in entities:
            await self._neo4j.upsert_entity(
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                entity_id=ent.id,
                label=ent.canonical_name,
                properties={
                    "canonical_name": ent.canonical_name,
                    "normalized_name": ent.normalized_name,
                    "entity_type": ent.entity_type,
                    "description": ent.description or "",
                    "aliases": list(ent.aliases_json or []),
                    "source_doc_ids": list(ent.source_doc_ids_json or []),
                    "mention_count": int(ent.mention_count or 1),
                    "status": ent.status,
                },
            )

        for rel in rels:
            src_docs = list(
                {str(ev.get("document_id")) for ev in (rel.evidence_json or []) if ev.get("document_id")}
            )
            await self._neo4j.link_entities(
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                source_id=rel.source_entity_id,
                target_id=rel.target_entity_id,
                relation_type=rel.relation_type,
                relationship_id=rel.id,
                confidence=int(rel.confidence),
                evidence_count=int(rel.evidence_count),
                source_doc_ids=src_docs,
            )

        return {
            "synced": True,
            "entities_synced": len(entities),
            "relationships_synced": len(rels),
        }
