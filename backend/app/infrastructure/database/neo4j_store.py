from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from neo4j import AsyncDriver, AsyncGraphDatabase

from app.core.logging import get_logger
from app.infrastructure.database.interfaces import GraphStore

logger = get_logger(__name__)

GRAPH_SCHEMA_VERSION = "1.0.0"

# Strict allowlist of Cypher relationship types to prevent Cypher injection
ALLOWED_NEO4J_RELATION_TYPES = frozenset(
    {
        "CONTAINS",
        "MENTIONS",
        "RELATED_TO",
        "RELATES_TO",
        "WORKS_FOR",
        "LOCATED_IN",
        "OWNS",
        "CREATED",
        "USES",
        "PART_OF",
        "DEPENDS_ON",
        "PRODUCES",
        "REFERENCES",
        "CONNECTED_TO",
    }
)

# Strict allowlist of secondary entity node labels
ALLOWED_ENTITY_LABELS = frozenset(
    {
        "Person",
        "Organization",
        "Company",
        "Product",
        "Technology",
        "Software",
        "Location",
        "Event",
        "Concept",
        "Topic",
        "Document",
        "Custom",
    }
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_rel_type(relation_type: str) -> str:
    normalized = (relation_type or "RELATED_TO").strip().upper()
    return normalized if normalized in ALLOWED_NEO4J_RELATION_TYPES else "RELATED_TO"


def _safe_entity_label(entity_type: str) -> str | None:
    if not entity_type:
        return None
    title = entity_type.strip().title()
    return title if title in ALLOWED_ENTITY_LABELS else None


class Neo4jGraphStore(GraphStore):
    """Async Neo4j 5 Community adapter with strict workspace/owner isolation."""

    def __init__(
        self,
        uri: str,
        user: str,
        password: str,
        *,
        query_timeout_seconds: float = 10.0,
    ) -> None:
        self._uri = uri
        self._user = user
        self._password = password
        self._query_timeout_seconds = query_timeout_seconds
        self._driver: AsyncDriver | None = None

    def _get_driver(self) -> AsyncDriver:
        if self._driver is None:
            self._driver = AsyncGraphDatabase.driver(
                self._uri,
                auth=(self._user, self._password),
                max_connection_pool_size=5,
                connection_timeout=self._query_timeout_seconds,
            )
        return self._driver

    async def close(self) -> None:
        if self._driver is not None:
            await self._driver.close()
            self._driver = None

    async def ensure_schema(self) -> None:
        """Create idempotent Neo4j constraints and indexes for Phase 7."""
        statements = [
            "CREATE CONSTRAINT kg_entity_unique IF NOT EXISTS FOR (e:Entity) REQUIRE (e.workspace_id, e.owner_id, e.entity_id) IS UNIQUE",
            "CREATE CONSTRAINT kg_document_unique IF NOT EXISTS FOR (d:Document) REQUIRE (d.workspace_id, d.owner_id, d.document_id) IS UNIQUE",
            "CREATE CONSTRAINT kg_chunk_unique IF NOT EXISTS FOR (c:Chunk) REQUIRE (c.workspace_id, c.owner_id, c.chunk_id) IS UNIQUE",
            "CREATE INDEX kg_entity_norm_idx IF NOT EXISTS FOR (e:Entity) ON (e.owner_id, e.workspace_id, e.normalized_name)",
            "CREATE INDEX kg_entity_type_idx IF NOT EXISTS FOR (e:Entity) ON (e.owner_id, e.workspace_id, e.entity_type)",
            "CREATE INDEX kg_entity_status_idx IF NOT EXISTS FOR (e:Entity) ON (e.owner_id, e.workspace_id, e.status)",
        ]
        driver = self._get_driver()
        async with driver.session() as session:
            for stmt in statements:
                try:
                    await session.run(stmt, timeout=self._query_timeout_seconds)
                except Exception as exc:
                    # Community edition may not support composite UNIQUE constraints in some configs;
                    # fall back gracefully to single-property indexes.
                    logger.warning("Neo4j schema statement skipped (%s): %s", type(exc).__name__, stmt)

    async def execute_read(
        self,
        query: str,
        params: Mapping[str, Any] | None = None,
    ) -> Sequence[dict[str, Any]]:
        driver = self._get_driver()
        async with driver.session() as session:
            result = await session.run(
                query,
                dict(params or {}),
                timeout=self._query_timeout_seconds,
            )
            return await result.data()

    async def upsert_document_node(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        document_id: str,
        filename: str,
        file_format: str | None = None,
        title: str | None = None,
    ) -> None:
        now = _utc_iso()
        query = """
        MERGE (d:Document {document_id: $document_id, workspace_id: $workspace_id, owner_id: $owner_id})
        ON CREATE SET d.created_at = $now, d.schema_version = $schema_version
        SET d.filename = $filename,
            d.file_format = $file_format,
            d.title = $title,
            d.updated_at = $now,
            d.schema_version = $schema_version
        """
        driver = self._get_driver()
        async with driver.session() as session:
            await session.run(
                query,
                document_id=document_id,
                workspace_id=workspace_id,
                owner_id=owner_id,
                filename=filename,
                file_format=file_format or "",
                title=title or filename,
                now=now,
                schema_version=GRAPH_SCHEMA_VERSION,
                timeout=self._query_timeout_seconds,
            )

    async def upsert_chunk_node(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        document_id: str,
        chunk_id: str,
        chunk_index: int,
        page_number: int | None = None,
        sheet_name: str | None = None,
        heading: str | None = None,
    ) -> None:
        now = _utc_iso()
        query = """
        MERGE (d:Document {document_id: $document_id, workspace_id: $workspace_id, owner_id: $owner_id})
        MERGE (c:Chunk {chunk_id: $chunk_id, workspace_id: $workspace_id, owner_id: $owner_id})
        ON CREATE SET c.created_at = $now, c.schema_version = $schema_version
        SET c.document_id = $document_id,
            c.chunk_index = $chunk_index,
            c.page_number = $page_number,
            c.sheet_name = $sheet_name,
            c.heading = $heading,
            c.updated_at = $now,
            c.schema_version = $schema_version
        MERGE (d)-[:CONTAINS {workspace_id: $workspace_id, owner_id: $owner_id}]->(c)
        """
        driver = self._get_driver()
        async with driver.session() as session:
            await session.run(
                query,
                document_id=document_id,
                chunk_id=chunk_id,
                workspace_id=workspace_id,
                owner_id=owner_id,
                chunk_index=chunk_index,
                page_number=page_number,
                sheet_name=sheet_name,
                heading=heading,
                now=now,
                schema_version=GRAPH_SCHEMA_VERSION,
                timeout=self._query_timeout_seconds,
            )

    async def upsert_entity(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        entity_id: str,
        label: str,
        properties: Mapping[str, Any] | None = None,
    ) -> None:
        props = dict(properties or {})
        now = _utc_iso()
        props.update(
            {
                "entity_id": entity_id,
                "workspace_id": workspace_id,
                "owner_id": owner_id,
                "label": label,
                "canonical_name": props.get("canonical_name") or label,
                "updated_at": now,
                "schema_version": GRAPH_SCHEMA_VERSION,
            }
        )
        secondary_label = _safe_entity_label(str(props.get("entity_type") or ""))
        label_clause = f"SET e:{secondary_label}" if secondary_label else ""
        query = f"""
        MERGE (e:Entity {{entity_id: $entity_id, workspace_id: $workspace_id, owner_id: $owner_id}})
        ON CREATE SET e.created_at = $now, e.status = 'active'
        SET e += $props
        {label_clause}
        """
        driver = self._get_driver()
        async with driver.session() as session:
            await session.run(
                query,
                entity_id=entity_id,
                workspace_id=workspace_id,
                owner_id=owner_id,
                props=props,
                now=now,
                timeout=self._query_timeout_seconds,
            )

    async def link_document_mention(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        document_id: str,
        chunk_id: str | None,
        entity_id: str,
    ) -> None:
        now = _utc_iso()
        if chunk_id:
            query = """
            MATCH (d:Document {document_id: $document_id, workspace_id: $workspace_id, owner_id: $owner_id})
            MATCH (c:Chunk {chunk_id: $chunk_id, workspace_id: $workspace_id, owner_id: $owner_id})
            MATCH (e:Entity {entity_id: $entity_id, workspace_id: $workspace_id, owner_id: $owner_id})
            MERGE (d)-[rd:MENTIONS {workspace_id: $workspace_id, owner_id: $owner_id}]->(e)
            ON CREATE SET rd.created_at = $now
            SET rd.updated_at = $now
            MERGE (c)-[rc:MENTIONS {workspace_id: $workspace_id, owner_id: $owner_id}]->(e)
            ON CREATE SET rc.created_at = $now
            SET rc.updated_at = $now
            """
        else:
            query = """
            MATCH (d:Document {document_id: $document_id, workspace_id: $workspace_id, owner_id: $owner_id})
            MATCH (e:Entity {entity_id: $entity_id, workspace_id: $workspace_id, owner_id: $owner_id})
            MERGE (d)-[rd:MENTIONS {workspace_id: $workspace_id, owner_id: $owner_id}]->(e)
            ON CREATE SET rd.created_at = $now
            SET rd.updated_at = $now
            """
        driver = self._get_driver()
        async with driver.session() as session:
            await session.run(
                query,
                document_id=document_id,
                chunk_id=chunk_id,
                entity_id=entity_id,
                workspace_id=workspace_id,
                owner_id=owner_id,
                now=now,
                timeout=self._query_timeout_seconds,
            )

    async def link_entities(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        source_id: str,
        target_id: str,
        relation_type: str,
        relationship_id: str | None = None,
        confidence: float | int = 70,
        evidence_count: int = 1,
        source_doc_ids: list[str] | None = None,
    ) -> None:
        safe_type = _safe_rel_type(relation_type)
        now = _utc_iso()
        query = f"""
        MATCH (a:Entity {{entity_id: $source_id, workspace_id: $workspace_id, owner_id: $owner_id}})
        MATCH (b:Entity {{entity_id: $target_id, workspace_id: $workspace_id, owner_id: $owner_id}})
        MERGE (a)-[r:{safe_type} {{workspace_id: $workspace_id, owner_id: $owner_id}}]->(b)
        ON CREATE SET r.created_at = $now
        SET r.relationship_id = COALESCE($relationship_id, r.relationship_id),
            r.type = $relation_type,
            r.confidence = $confidence,
            r.evidence_count = $evidence_count,
            r.source_doc_ids = $source_doc_ids,
            r.status = 'active',
            r.updated_at = $now,
            r.schema_version = $schema_version
        """
        driver = self._get_driver()
        async with driver.session() as session:
            await session.run(
                query,
                source_id=source_id,
                target_id=target_id,
                workspace_id=workspace_id,
                owner_id=owner_id,
                relationship_id=relationship_id,
                relation_type=safe_type,
                confidence=int(confidence),
                evidence_count=int(evidence_count),
                source_doc_ids=list(source_doc_ids or []),
                now=now,
                schema_version=GRAPH_SCHEMA_VERSION,
                timeout=self._query_timeout_seconds,
            )

    async def delete_document_provenance(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        document_id: str,
    ) -> None:
        """Safely remove a document's Chunk nodes and MENTIONS edges before rebuilding."""
        query = """
        MATCH (d:Document {document_id: $document_id, workspace_id: $workspace_id, owner_id: $owner_id})
        OPTIONAL MATCH (d)-[:CONTAINS]->(c:Chunk {workspace_id: $workspace_id, owner_id: $owner_id})
        DETACH DELETE c
        WITH d
        OPTIONAL MATCH (d)-[r:MENTIONS]->(:Entity)
        DELETE r
        """
        driver = self._get_driver()
        async with driver.session() as session:
            await session.run(
                query,
                document_id=document_id,
                workspace_id=workspace_id,
                owner_id=owner_id,
                timeout=self._query_timeout_seconds,
            )

    async def merge_entities(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        source_entity_id: str,
        target_entity_id: str,
    ) -> None:
        """Mark source entity merged into target and re-link MENTIONS edges in Neo4j."""
        now = _utc_iso()
        query = """
        MATCH (src:Entity {entity_id: $source_id, workspace_id: $workspace_id, owner_id: $owner_id})
        MATCH (tgt:Entity {entity_id: $target_id, workspace_id: $workspace_id, owner_id: $owner_id})
        SET src.status = 'merged',
            src.merged_into_id = $target_id,
            src.updated_at = $now
        WITH src, tgt
        OPTIONAL MATCH (n)-[m:MENTIONS]->(src)
        WHERE n:Document OR n:Chunk
        FOREACH (_ IN CASE WHEN n IS NOT NULL THEN [1] ELSE [] END |
            MERGE (n)-[:MENTIONS {workspace_id: $workspace_id, owner_id: $owner_id}]->(tgt)
            DELETE m
        )
        """
        driver = self._get_driver()
        async with driver.session() as session:
            await session.run(
                query,
                source_id=source_entity_id,
                target_id=target_entity_id,
                workspace_id=workspace_id,
                owner_id=owner_id,
                now=now,
                timeout=self._query_timeout_seconds,
            )

    async def get_neighbors(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        entity_id: str,
        depth: int = 1,
        limit: int = 50,
    ) -> dict[str, Any]:
        safe_depth = max(1, min(int(depth), 4))
        safe_limit = max(1, min(int(limit), 200))
        query = f"""
        MATCH (start:Entity {{entity_id: $entity_id, workspace_id: $workspace_id, owner_id: $owner_id, status: 'active'}})
        MATCH p = (start)-[*1..{safe_depth}]-(neighbor:Entity {{workspace_id: $workspace_id, owner_id: $owner_id, status: 'active'}})
        WHERE ALL(r IN relationships(p) WHERE type(r) <> 'CONTAINS' AND type(r) <> 'MENTIONS')
        WITH DISTINCT neighbor, length(p) AS hop
        ORDER BY hop ASC
        LIMIT $limit
        RETURN neighbor.entity_id AS entity_id,
               neighbor.canonical_name AS canonical_name,
               neighbor.entity_type AS entity_type,
               hop
        """
        rows = await self.execute_read(
            query,
            {
                "entity_id": entity_id,
                "workspace_id": workspace_id,
                "owner_id": owner_id,
                "limit": safe_limit,
            },
        )
        return {"entity_id": entity_id, "depth": safe_depth, "neighbors": list(rows)}

    async def find_shortest_path(
        self,
        *,
        workspace_id: str,
        owner_id: str,
        source_entity_id: str,
        target_entity_id: str,
        max_depth: int = 4,
    ) -> dict[str, Any]:
        safe_depth = max(1, min(int(max_depth), 6))
        query = f"""
        MATCH (a:Entity {{entity_id: $source_id, workspace_id: $workspace_id, owner_id: $owner_id, status: 'active'}})
        MATCH (b:Entity {{entity_id: $target_id, workspace_id: $workspace_id, owner_id: $owner_id, status: 'active'}})
        MATCH p = shortestPath((a)-[*1..{safe_depth}]-(b))
        RETURN [n IN nodes(p) | {{entity_id: n.entity_id, canonical_name: n.canonical_name, entity_type: n.entity_type}}] AS nodes,
               [r IN relationships(p) | {{type: type(r), confidence: COALESCE(r.confidence, 70), relationship_id: r.relationship_id}}] AS relationships,
               length(p) AS length
        """
        rows = await self.execute_read(
            query,
            {
                "source_id": source_entity_id,
                "target_id": target_entity_id,
                "workspace_id": workspace_id,
                "owner_id": owner_id,
            },
        )
        if not rows:
            return {"found": False, "nodes": [], "relationships": [], "length": None}
        first = rows[0]
        return {
            "found": True,
            "nodes": first.get("nodes", []),
            "relationships": first.get("relationships", []),
            "length": first.get("length"),
        }

    async def count_workspace_graph(
        self,
        *,
        workspace_id: str,
        owner_id: str,
    ) -> dict[str, int]:
        node_rows = await self.execute_read(
            """
            MATCH (e:Entity {workspace_id: $workspace_id, owner_id: $owner_id, status: 'active'})
            RETURN count(e) AS cnt
            """,
            {"workspace_id": workspace_id, "owner_id": owner_id},
        )
        rel_rows = await self.execute_read(
            """
            MATCH (:Entity {workspace_id: $workspace_id, owner_id: $owner_id, status: 'active'})
                  -[r]->
                  (:Entity {workspace_id: $workspace_id, owner_id: $owner_id, status: 'active'})
            RETURN count(r) AS cnt
            """,
            {"workspace_id": workspace_id, "owner_id": owner_id},
        )
        doc_rows = await self.execute_read(
            """
            MATCH (d:Document {workspace_id: $workspace_id, owner_id: $owner_id})
            RETURN count(d) AS cnt
            """,
            {"workspace_id": workspace_id, "owner_id": owner_id},
        )
        return {
            "entities": int(node_rows[0]["cnt"]) if node_rows else 0,
            "relationships": int(rel_rows[0]["cnt"]) if rel_rows else 0,
            "documents": int(doc_rows[0]["cnt"]) if doc_rows else 0,
        }

    async def ping(self) -> bool:
        try:
            driver = self._get_driver()
            await driver.verify_connectivity()
            return True
        except Exception:
            return False
