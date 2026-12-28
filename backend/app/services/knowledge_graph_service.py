from collections import deque
from uuid import uuid4

import networkx as nx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, NotFoundException
from app.infrastructure.database.models import (
    KnowledgeEntityMergeRecord,
    KnowledgeGraphJobRecord,
)
from app.infrastructure.database.neo4j_store import Neo4jGraphStore
from app.infrastructure.tasks.celery_queue import CeleryTaskQueue
from app.repositories.document_repository import DocumentRepository
from app.repositories.knowledge_graph_repository import KnowledgeGraphRepository
from app.schemas.knowledge_graph import (
    BatchGraphBuildRequest,
    BatchGraphBuildResponse,
    EntityAliasesResponse,
    EntityListResponse,
    EntityMergeListResponse,
    EntityMergeRequest,
    EntityMergeResponse,
    EntityResponse,
    EntitySourceDocsResponse,
    GraphEdgeDTO,
    GraphNodeDTO,
    GraphOverviewAnalyticsResponse,
    GraphSyncResponse,
    KnowledgeGraphJobListResponse,
    KnowledgeGraphJobResponse,
    PathResponse,
    RelationshipEvidenceResponse,
    RelationshipListResponse,
    RelationshipResponse,
    SubgraphResponse,
    TraverseRequest,
)
from app.services.file_validation_service import validate_scope_identifier
from app.services.knowledge_graph.graph_builder import KnowledgeGraphBuilder


class KnowledgeGraphService:
    """High-level Phase 7 Knowledge Graph service enforcing strict owner/workspace isolation."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        neo4j_store: Neo4jGraphStore | None = None,
        task_queue: CeleryTaskQueue | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._neo4j = neo4j_store or (
            Neo4jGraphStore(
                uri=settings.neo4j_uri,
                user=settings.neo4j_user,
                password=settings.neo4j_password,
            )
            if settings.neo4j_configured
            else None
        )
        self._queue = task_queue
        self._kg = KnowledgeGraphRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._docs = DocumentRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)

    def _builder(self) -> KnowledgeGraphBuilder:
        return KnowledgeGraphBuilder(
            session=self._session,
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            neo4j_store=self._neo4j,
        )

    async def build_document_graph(
        self,
        document_id: str,
        *,
        rebuild: bool = False,
        async_mode: bool = False,
    ) -> KnowledgeGraphJobResponse:
        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")

        if async_mode and self._queue is not None:
            job = KnowledgeGraphJobRecord(
                id=f"kgjob_{uuid4().hex}",
                document_id=document_id,
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                status="queued",
                stage="queued",
            )
            await self._kg.add_job(job)
            await self._session.commit()
            try:
                dispatch = await self._queue.enqueue(
                    "rk_grid.tasks.build_knowledge_graph",
                    {
                        "job_id": job.id,
                        "document_id": document_id,
                        "owner_id": self._owner_id,
                        "workspace_id": self._workspace_id,
                        "rebuild": rebuild,
                    },
                    queue="processing",
                    priority=5,
                )
                job.celery_task_id = dispatch.task_id
                await self._session.commit()
                await self._session.refresh(job)
                return KnowledgeGraphJobResponse.model_validate(job)
            except Exception as exc:
                job.status = "failed"
                job.stage = "enqueue_failed"
                job.error_message = f"Broker unavailable: {type(exc).__name__}"
                await self._session.commit()
                raise AppException(
                    message="Task broker unavailable for async graph construction.",
                    code="BROKER_UNAVAILABLE",
                    status_code=503,
                ) from exc

        job = await self._builder().build_for_document(document_id, rebuild=rebuild)
        return KnowledgeGraphJobResponse.model_validate(job)

    async def build_batch_graphs(self, payload: BatchGraphBuildRequest) -> BatchGraphBuildResponse:
        jobs: list[KnowledgeGraphJobResponse] = []
        succeeded = 0
        failed = 0
        for doc_id in payload.document_ids:
            try:
                job = await self.build_document_graph(
                    doc_id,
                    rebuild=payload.rebuild,
                    async_mode=payload.async_mode,
                )
                jobs.append(job)
                if job.status in {"completed", "completed_unsynced", "queued"}:
                    succeeded += 1
                else:
                    failed += 1
            except (NotFoundException, AppException):
                failed += 1
        return BatchGraphBuildResponse(
            total_requested=len(payload.document_ids),
            succeeded=succeeded,
            failed=failed,
            jobs=jobs,
        )

    async def retry_job(self, job_id: str) -> KnowledgeGraphJobResponse:
        job = await self._kg.get_job(job_id)
        if job is None:
            raise NotFoundException(f"Knowledge graph job '{job_id}' not found.")
        if job.status not in {"failed", "completed_unsynced"}:
            raise AppException(
                message=f"Job cannot be retried in status '{job.status}'.",
                code="JOB_NOT_RETRYABLE",
                status_code=409,
            )
        rebuilt = await self._builder().build_for_document(
            job.document_id,
            job_id=job.id,
            rebuild=True,
        )
        return KnowledgeGraphJobResponse.model_validate(rebuilt)

    async def list_jobs(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        document_id: str | None = None,
    ) -> KnowledgeGraphJobListResponse:
        items = await self._kg.list_jobs(limit=limit, offset=offset, status=status, document_id=document_id)
        total = await self._kg.count_jobs(status=status, document_id=document_id)
        return KnowledgeGraphJobListResponse(
            items=[KnowledgeGraphJobResponse.model_validate(j) for j in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_job(self, job_id: str) -> KnowledgeGraphJobResponse:
        job = await self._kg.get_job(job_id)
        if job is None:
            raise NotFoundException(f"Knowledge graph job '{job_id}' not found.")
        return KnowledgeGraphJobResponse.model_validate(job)

    async def reconcile_neo4j(self) -> GraphSyncResponse:
        result = await self._builder().sync_workspace_to_neo4j()
        return GraphSyncResponse(**result)

    # --- Entities ---
    async def list_entities(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        entity_type: str | None = None,
        query: str | None = None,
    ) -> EntityListResponse:
        items = await self._kg.list_active_entities(
            limit=limit,
            offset=offset,
            entity_type=entity_type,
            query=query,
        )
        total = await self._kg.count_active_entities(entity_type=entity_type, query=query)
        return EntityListResponse(
            items=[EntityResponse.model_validate(e) for e in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_entity(self, entity_id: str) -> EntityResponse:
        ent = await self._kg.get_entity(entity_id)
        if ent is None:
            raise NotFoundException(f"Entity '{entity_id}' not found.")
        return EntityResponse.model_validate(ent)

    async def get_entity_aliases(self, entity_id: str) -> EntityAliasesResponse:
        ent = await self._kg.get_entity(entity_id)
        if ent is None:
            raise NotFoundException(f"Entity '{entity_id}' not found.")
        return EntityAliasesResponse(
            entity_id=ent.id,
            canonical_name=ent.canonical_name,
            aliases=list(ent.aliases_json or []),
        )

    async def get_entity_documents(self, entity_id: str) -> EntitySourceDocsResponse:
        ent = await self._kg.get_entity(entity_id)
        if ent is None:
            raise NotFoundException(f"Entity '{entity_id}' not found.")
        return EntitySourceDocsResponse(
            entity_id=ent.id,
            canonical_name=ent.canonical_name,
            document_ids=list(ent.source_doc_ids_json or []),
            chunk_ids=list(ent.source_chunk_ids_json or []),
        )

    async def list_ambiguous_candidates(self) -> list[dict]:
        jobs = await self._kg.list_jobs(limit=25)
        candidates: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for job in jobs:
            for item in job.ambiguous_candidates_json or []:
                key = (str(item.get("incoming_name")), str(item.get("existing_entity_id")))
                if key not in seen:
                    seen.add(key)
                    candidates.append(item)
        return candidates

    async def merge_entities(self, payload: EntityMergeRequest) -> EntityMergeResponse:
        if payload.source_entity_id == payload.target_entity_id:
            raise AppException(
                message="Cannot merge an entity into itself.",
                code="INVALID_MERGE",
                status_code=400,
            )
        src = await self._kg.get_entity(payload.source_entity_id)
        tgt = await self._kg.get_entity(payload.target_entity_id)
        if src is None or tgt is None:
            raise NotFoundException("Source or target entity not found in workspace.")
        if src.status != "active" or tgt.status != "active":
            raise AppException(
                message="Both source and target entities must be active to merge.",
                code="INVALID_MERGE_STATE",
                status_code=409,
            )

        aliases_moved = list(dict.fromkeys([src.canonical_name, *(src.aliases_json or [])]))
        tgt.aliases_json = list(dict.fromkeys([*(tgt.aliases_json or []), *aliases_moved]))
        tgt.source_doc_ids_json = list(
            dict.fromkeys([*(tgt.source_doc_ids_json or []), *(src.source_doc_ids_json or [])])
        )
        tgt.source_chunk_ids_json = list(
            dict.fromkeys([*(tgt.source_chunk_ids_json or []), *(src.source_chunk_ids_json or [])])
        )
        tgt.mention_count = (tgt.mention_count or 0) + (src.mention_count or 0)

        src.status = "merged"
        src.merged_into_id = tgt.id

        # Repoint active relationships from source -> target (avoiding self-loops & duplicates)
        src_rels = await self._kg.list_relationships(entity_id=src.id, limit=500)
        for rel in src_rels:
            new_src = tgt.id if rel.source_entity_id == src.id else rel.source_entity_id
            new_tgt = tgt.id if rel.target_entity_id == src.id else rel.target_entity_id
            if new_src == new_tgt:
                rel.status = "merged_removed"
                continue
            dup = await self._kg.find_relationship(
                source_entity_id=new_src,
                target_entity_id=new_tgt,
                relation_type=rel.relation_type,
            )
            if dup is not None and dup.id != rel.id:
                merged_ev = list(dup.evidence_json or []) + list(rel.evidence_json or [])
                dup.evidence_json = merged_ev
                dup.evidence_count = len(merged_ev)
                dup.confidence = max(int(dup.confidence), int(rel.confidence))
                rel.status = "merged_removed"
            else:
                rel.source_entity_id = new_src
                rel.target_entity_id = new_tgt

        await self._kg.recompute_entity_degrees()

        merge_rec = KnowledgeEntityMergeRecord(
            id=f"kgm_{uuid4().hex}",
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            source_entity_id=src.id,
            target_entity_id=tgt.id,
            reason=payload.reason,
            aliases_moved_json=aliases_moved,
        )
        await self._kg.add_merge(merge_rec)
        await self._session.commit()

        # Best-effort Neo4j sync
        if self._neo4j is not None:
            try:
                await self._neo4j.merge_entities(
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    source_entity_id=src.id,
                    target_entity_id=tgt.id,
                )
            except Exception:
                pass

        return EntityMergeResponse.model_validate(merge_rec)

    async def list_merges(self, *, limit: int = 50, offset: int = 0) -> EntityMergeListResponse:
        items = await self._kg.list_merges(limit=limit, offset=offset)
        return EntityMergeListResponse(
            items=[EntityMergeResponse.model_validate(m) for m in items],
            total=len(items),
        )

    # --- Relationships ---
    async def list_relationships(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        relation_type: str | None = None,
        entity_id: str | None = None,
        min_confidence: int | None = None,
    ) -> RelationshipListResponse:
        items = await self._kg.list_relationships(
            limit=limit,
            offset=offset,
            relation_type=relation_type,
            entity_id=entity_id,
            min_confidence=min_confidence,
        )
        total = await self._kg.count_relationships(
            relation_type=relation_type,
            entity_id=entity_id,
            min_confidence=min_confidence,
        )
        return RelationshipListResponse(
            items=[RelationshipResponse.model_validate(r) for r in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_relationship(self, relationship_id: str) -> RelationshipResponse:
        rel = await self._kg.get_relationship(relationship_id)
        if rel is None:
            raise NotFoundException(f"Relationship '{relationship_id}' not found.")
        return RelationshipResponse.model_validate(rel)

    async def get_relationship_evidence(self, relationship_id: str) -> RelationshipEvidenceResponse:
        rel = await self._kg.get_relationship(relationship_id)
        if rel is None:
            raise NotFoundException(f"Relationship '{relationship_id}' not found.")
        return RelationshipEvidenceResponse(
            relationship_id=rel.id,
            relation_type=rel.relation_type,
            source_entity_id=rel.source_entity_id,
            target_entity_id=rel.target_entity_id,
            confidence=int(rel.confidence),
            evidence=list(rel.evidence_json or []),
        )

    # --- Exploration (scoped, parameterized, depth & size limited) ---
    async def _to_node_dto(self, ent) -> GraphNodeDTO:
        return GraphNodeDTO(
            id=ent.id,
            label=ent.canonical_name,
            entity_type=ent.entity_type,
            degree=int(ent.degree or 0),
            mention_count=int(ent.mention_count or 1),
            description=ent.description,
            aliases=list(ent.aliases_json or []),
            source_doc_ids=list(ent.source_doc_ids_json or []),
        )

    async def traverse(self, payload: TraverseRequest) -> SubgraphResponse:
        start = await self._kg.get_entity(payload.start_entity_id)
        if start is None or start.status != "active":
            raise NotFoundException(f"Entity '{payload.start_entity_id}' not found.")

        all_entities = {e.id: e for e in await self._kg.list_active_entities(limit=2000)}
        all_rels = await self._kg.list_relationships(
            limit=5000,
            min_confidence=payload.min_confidence,
        )
        allowed_types = {t.upper() for t in payload.relation_types} if payload.relation_types else None

        adj: dict[str, list] = {}
        for rel in all_rels:
            if allowed_types and rel.relation_type.upper() not in allowed_types:
                continue
            adj.setdefault(rel.source_entity_id, []).append(rel)
            adj.setdefault(rel.target_entity_id, []).append(rel)

        visited_nodes: dict[str, object] = {start.id: start}
        visited_edges: dict[str, object] = {}
        queue: deque[tuple[str, int]] = deque([(start.id, 0)])
        truncated = False

        while queue:
            current_id, hop = queue.popleft()
            if hop >= payload.depth:
                continue
            for rel in adj.get(current_id, []):
                other_id = rel.target_entity_id if rel.source_entity_id == current_id else rel.source_entity_id
                if other_id not in all_entities:
                    continue
                if other_id not in visited_nodes:
                    if len(visited_nodes) >= payload.limit:
                        truncated = True
                        continue
                    visited_nodes[other_id] = all_entities[other_id]
                    queue.append((other_id, hop + 1))
                visited_edges[rel.id] = rel

        return SubgraphResponse(
            nodes=[await self._to_node_dto(n) for n in visited_nodes.values()],
            edges=[
                GraphEdgeDTO(
                    id=r.id,
                    source=r.source_entity_id,
                    target=r.target_entity_id,
                    relation_type=r.relation_type,
                    confidence=int(r.confidence),
                    evidence_count=int(r.evidence_count),
                )
                for r in visited_edges.values()
            ],
            depth=payload.depth,
            truncated=truncated,
        )

    async def get_neighbors(
        self,
        entity_id: str,
        *,
        depth: int = 1,
        limit: int = 50,
    ) -> SubgraphResponse:
        return await self.traverse(
            TraverseRequest(start_entity_id=entity_id, depth=depth, limit=limit)
        )

    async def find_path(
        self,
        *,
        source_entity_id: str,
        target_entity_id: str,
        max_depth: int = 4,
    ) -> PathResponse:
        src = await self._kg.get_entity(source_entity_id)
        tgt = await self._kg.get_entity(target_entity_id)
        if src is None or tgt is None:
            raise NotFoundException("Source or target entity not found in workspace.")

        all_entities = {e.id: e for e in await self._kg.list_active_entities(limit=2000)}
        all_rels = await self._kg.list_relationships(limit=5000)
        g = nx.Graph()
        for eid in all_entities:
            g.add_node(eid)
        edge_lookup: dict[tuple[str, str], object] = {}
        for rel in all_rels:
            if rel.source_entity_id in all_entities and rel.target_entity_id in all_entities:
                g.add_edge(rel.source_entity_id, rel.target_entity_id)
                edge_lookup[(rel.source_entity_id, rel.target_entity_id)] = rel
                edge_lookup[(rel.target_entity_id, rel.source_entity_id)] = rel

        try:
            node_ids = nx.shortest_path(g, source=source_entity_id, target=target_entity_id)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return PathResponse(
                found=False,
                source_entity_id=source_entity_id,
                target_entity_id=target_entity_id,
            )

        if len(node_ids) - 1 > max_depth:
            return PathResponse(
                found=False,
                source_entity_id=source_entity_id,
                target_entity_id=target_entity_id,
            )

        path_edges: list[GraphEdgeDTO] = []
        for a, b in zip(node_ids, node_ids[1:]):
            rel = edge_lookup.get((a, b))
            if rel is not None:
                path_edges.append(
                    GraphEdgeDTO(
                        id=rel.id,
                        source=rel.source_entity_id,
                        target=rel.target_entity_id,
                        relation_type=rel.relation_type,
                        confidence=int(rel.confidence),
                        evidence_count=int(rel.evidence_count),
                    )
                )

        return PathResponse(
            found=True,
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            length=len(node_ids) - 1,
            nodes=[await self._to_node_dto(all_entities[nid]) for nid in node_ids],
            edges=path_edges,
        )

    async def get_document_graph(self, document_id: str) -> SubgraphResponse:
        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        entities = await self._kg.list_entities_for_document(document_id)
        ent_ids = {e.id for e in entities}
        rels = await self._kg.list_relationships(limit=5000)
        doc_rels = [r for r in rels if r.source_entity_id in ent_ids and r.target_entity_id in ent_ids]
        return SubgraphResponse(
            nodes=[await self._to_node_dto(e) for e in entities],
            edges=[
                GraphEdgeDTO(
                    id=r.id,
                    source=r.source_entity_id,
                    target=r.target_entity_id,
                    relation_type=r.relation_type,
                    confidence=int(r.confidence),
                    evidence_count=int(r.evidence_count),
                )
                for r in doc_rels
            ],
            depth=1,
            truncated=False,
        )

    async def get_topic_graph(self, topic: str, *, limit: int = 50) -> SubgraphResponse:
        matches = await self._kg.list_active_entities(query=topic, limit=10)
        if not matches:
            return SubgraphResponse(nodes=[], edges=[], depth=1, truncated=False)
        return await self.traverse(
            TraverseRequest(start_entity_id=matches[0].id, depth=2, limit=limit)
        )

    # --- Analytics ---
    async def get_overview_analytics(self) -> GraphOverviewAnalyticsResponse:
        entities = await self._kg.list_active_entities(limit=2000)
        rels = await self._kg.list_relationships(limit=5000)
        by_type = await self._kg.count_entities_by_type()
        rel_by_type = await self._kg.count_relationships_by_type()
        jobs_by_status = await self._kg.count_jobs_by_status()
        total_docs = await self._kg.count_total_documents()

        covered_doc_ids: set[str] = set()
        for e in entities:
            covered_doc_ids.update(e.source_doc_ids_json or [])
        covered_docs = len(covered_doc_ids)
        coverage = round((covered_docs / total_docs) * 100.0, 1) if total_docs > 0 else 0.0

        isolated = sum(1 for e in entities if int(e.degree or 0) == 0)

        g = nx.Graph()
        for e in entities:
            g.add_node(e.id)
        for r in rels:
            if g.has_node(r.source_entity_id) and g.has_node(r.target_entity_id):
                g.add_edge(r.source_entity_id, r.target_entity_id)
        components = nx.number_connected_components(g) if len(g.nodes) > 0 else 0

        neo4j_ok = False
        if self._neo4j is not None:
            try:
                neo4j_ok = await self._neo4j.ping()
            except Exception:
                neo4j_ok = False

        most_connected = [EntityResponse.model_validate(e) for e in entities[:10]]
        return GraphOverviewAnalyticsResponse(
            workspace_id=self._workspace_id,
            total_entities=len(entities),
            total_relationships=len(rels),
            isolated_entities=isolated,
            connected_components=components,
            total_jobs=sum(jobs_by_status.values()),
            jobs_by_status=jobs_by_status,
            total_documents=total_docs,
            covered_documents=covered_docs,
            coverage_percent=coverage,
            neo4j_reachable=neo4j_ok,
            most_connected=most_connected,
            entities_by_type=by_type,
            relationships_by_type=rel_by_type,
        )
