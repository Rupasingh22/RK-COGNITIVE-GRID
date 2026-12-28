import asyncio
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.infrastructure.database.models import (
    KnowledgeEntityRecord,
    KnowledgeRelationshipRecord,
)
from app.infrastructure.database.neo4j_store import (
    _safe_entity_label,
    _safe_rel_type,
)
from app.services.knowledge_graph.entity_extractor import (
    EntityExtractorStrategy,
    RuleBasedEntityExtractor,
    extract_entities_from_units,
)
from app.services.knowledge_graph.entity_resolver import (
    EntityResolver,
    normalize_entity_name,
)
from app.services.knowledge_graph.models import (
    EntityCategory,
    ExtractedEntity,
    TextUnit,
)
from app.services.knowledge_graph.relationship_extractor import (
    RuleBasedRelationshipExtractor,
)


class BrokenExtractor(EntityExtractorStrategy):
    def extract(self, unit: TextUnit) -> list[ExtractedEntity]:
        raise RuntimeError("Malformed extractor failure")


def test_entity_extraction_categories_and_provenance() -> None:
    unit = TextUnit(
        document_id="doc_1",
        chunk_id="chk_1",
        section_ids=["sec_1"],
        page_number=2,
        heading="Platform Architecture",
        text=(
            "Acme Systems built a distributed processing platform using FastAPI, "
            "PostgreSQL, Neo4j, and Python. It is headquartered in Austin. "
            "Dr. Jane Doe authored the core specification."
        ),
    )
    extractor = RuleBasedEntityExtractor()
    ents = extractor.extract(unit)
    by_name = {e.canonical_name: e for e in ents}

    assert "FastAPI" in by_name
    assert by_name["FastAPI"].entity_type == EntityCategory.SOFTWARE.value
    assert "PostgreSQL" in by_name
    assert "Neo4j" in by_name
    assert "Python" in by_name
    assert by_name["Python"].entity_type == EntityCategory.TECHNOLOGY.value
    assert "Platform Architecture" in by_name
    assert by_name["Platform Architecture"].entity_type == EntityCategory.TOPIC.value
    assert "Acme Systems" in by_name
    assert "Jane Doe" in by_name
    assert by_name["Jane Doe"].entity_type == EntityCategory.PERSON.value
    assert "Austin" in by_name
    assert by_name["Austin"].entity_type == EntityCategory.LOCATION.value

    # Check provenance preservation
    prov = by_name["FastAPI"].provenance
    assert prov is not None
    assert prov.document_id == "doc_1"
    assert prov.chunk_id == "chk_1"
    assert prov.page_number == 2
    assert prov.section_ids == ["sec_1"]


def test_entity_extraction_empty_and_malformed_resilience() -> None:
    extractor = RuleBasedEntityExtractor()
    assert extractor.extract(TextUnit(document_id="d", text="   ")) == []

    # Broken strategy should not crash batch extraction
    res = extract_entities_from_units(
        [TextUnit(document_id="d", text="Python and Neo4j")],
        strategy=BrokenExtractor(),
    )
    assert res == []


def test_entity_extraction_aliases() -> None:
    unit = TextUnit(
        document_id="doc_2",
        text="IBM and Microsoft collaborate on enterprise Knowledge Graph standards.",
    )
    ents = RuleBasedEntityExtractor().extract(unit)
    names = {e.canonical_name for e in ents}
    assert "International Business Machines" in names
    assert "Microsoft Corporation" in names
    assert "Knowledge Graph" in names


def test_relationship_extraction_direction_and_evidence() -> None:
    unit = TextUnit(
        document_id="doc_3",
        chunk_id="chk_9",
        page_number=4,
        text="Acme Systems uses FastAPI. Dr. Jane Doe works for Acme Systems. Acme Systems is located in Austin.",
    )
    ents = RuleBasedEntityExtractor().extract(unit)
    rels = RuleBasedRelationshipExtractor().extract(unit, ents)
    triples = {(r.source_canonical, r.relation_type, r.target_canonical) for r in rels}

    assert ("Acme Systems", "USES", "FastAPI") in triples
    assert ("Jane Doe", "WORKS_FOR", "Acme Systems") in triples
    assert ("Acme Systems", "LOCATED_IN", "Austin") in triples

    for r in rels:
        assert r.evidence is not None
        assert r.evidence.document_id == "doc_3"
        assert r.evidence.chunk_id == "chk_9"
        assert r.evidence.page_number == 4
        assert r.confidence >= 60


def test_relationship_extraction_deduplicates_within_unit() -> None:
    unit = TextUnit(
        document_id="doc_4",
        text="Acme Systems uses Python. Acme Systems uses Python in production.",
    )
    ents = RuleBasedEntityExtractor().extract(unit)
    rels = RuleBasedRelationshipExtractor().extract(unit, ents)
    uses_python = [
        r
        for r in rels
        if r.source_canonical == "Acme Systems"
        and r.relation_type == "USES"
        and r.target_canonical == "Python"
    ]
    assert len(uses_python) == 1


def test_entity_normalization_and_resolution() -> None:
    assert normalize_entity_name("IBM") == "international business machines"
    assert normalize_entity_name("International Business Machines") == "international business machines"
    assert normalize_entity_name("Microsoft") == "microsoft"
    assert normalize_entity_name("Microsoft Corporation") == "microsoft"
    assert normalize_entity_name("  Acme   Systems, Inc. ") == "acme systems"

    existing_ibm = KnowledgeEntityRecord(
        id="ent_ibm",
        workspace_id="ws1",
        owner_id="owner1",
        canonical_name="International Business Machines",
        normalized_name="international business machines",
        entity_type="Company",
        aliases_json=["IBM"],
        source_doc_ids_json=["doc_1"],
        source_chunk_ids_json=[],
        mention_count=2,
        degree=1,
        status="active",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    resolver = EntityResolver(auto_merge_threshold=0.94, ambiguous_threshold=0.80)

    # Exact alias match resolves cleanly
    matched, amb = resolver.resolve(
        ExtractedEntity(mention="IBM", canonical_name="IBM", entity_type="Company", aliases=["IBM"]),
        [existing_ibm],
    )
    assert matched is not None
    assert matched.id == "ent_ibm"
    assert amb == []

    # Type mismatch should NOT merge
    matched_wrong_type, _ = resolver.resolve(
        ExtractedEntity(mention="IBM", canonical_name="IBM", entity_type="Location"),
        [existing_ibm],
    )
    assert matched_wrong_type is None

    # Conservative similarity band flags ambiguous without auto-merging
    existing_cog = KnowledgeEntityRecord(
        id="ent_cog",
        workspace_id="ws1",
        owner_id="owner1",
        canonical_name="Cognitive Platform",
        normalized_name="cognitive platform",
        entity_type="Concept",
        aliases_json=[],
        source_doc_ids_json=[],
        source_chunk_ids_json=[],
        mention_count=1,
        degree=0,
        status="active",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    matched_amb, amb_list = resolver.resolve(
        ExtractedEntity(mention="Cognitive Platforms", canonical_name="Cognitive Platforms", entity_type="Concept"),
        [existing_cog],
    )
    # High similarity (18/19 ~ 0.947) auto-matches; slightly different lands in review band
    assert matched_amb is not None or len(amb_list) >= 1

    matched_review, review_list = resolver.resolve(
        ExtractedEntity(mention="Cognitive Platform v2", canonical_name="Cognitive Platform v2", entity_type="Concept"),
        [existing_cog],
    )
    assert matched_review is None
    assert len(review_list) == 1
    assert review_list[0].existing_entity_id == "ent_cog"


def test_neo4j_allowlists_prevent_cypher_injection() -> None:
    assert _safe_rel_type("USES") == "USES"
    assert _safe_rel_type("works_for") == "WORKS_FOR"
    assert _safe_rel_type("DROP; MATCH (n) DETACH DELETE n //") == "RELATED_TO"
    assert _safe_entity_label("software") == "Software"
    assert _safe_entity_label("BadLabel; DELETE") is None


def test_knowledge_graph_routes_registered() -> None:
    from app.main import app

    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/api/v1/knowledge-graph/build/{document_id}",
        "/api/v1/knowledge-graph/build/batch",
        "/api/v1/knowledge-graph/rebuild/{document_id}",
        "/api/v1/knowledge-graph/jobs",
        "/api/v1/knowledge-graph/jobs/{job_id}",
        "/api/v1/knowledge-graph/jobs/{job_id}/retry",
        "/api/v1/knowledge-graph/sync/reconcile",
        "/api/v1/knowledge-graph/entities",
        "/api/v1/knowledge-graph/entities/search",
        "/api/v1/knowledge-graph/entities/ambiguous",
        "/api/v1/knowledge-graph/entities/merge",
        "/api/v1/knowledge-graph/merges",
        "/api/v1/knowledge-graph/entities/{entity_id}",
        "/api/v1/knowledge-graph/entities/{entity_id}/aliases",
        "/api/v1/knowledge-graph/entities/{entity_id}/documents",
        "/api/v1/knowledge-graph/entities/{entity_id}/neighbors",
        "/api/v1/knowledge-graph/relationships",
        "/api/v1/knowledge-graph/relationships/{relationship_id}",
        "/api/v1/knowledge-graph/relationships/{relationship_id}/evidence",
        "/api/v1/knowledge-graph/traverse",
        "/api/v1/knowledge-graph/paths",
        "/api/v1/knowledge-graph/documents/{document_id}/graph",
        "/api/v1/knowledge-graph/topics/{topic}/graph",
        "/api/v1/knowledge-graph/analytics/overview",
        "/api/v1/knowledge-graph/analytics/entities",
        "/api/v1/knowledge-graph/analytics/relationships",
        "/api/v1/knowledge-graph/analytics/coverage",
    }
    missing = expected - paths
    assert not missing, f"Missing KG routes: {missing}"


def test_celery_kg_task_registered() -> None:
    import app.infrastructure.tasks.tasks  # noqa: F401
    from app.infrastructure.tasks.celery_app import TASK_ROUTES, celery_app

    assert "rk_grid.tasks.build_knowledge_graph" in TASK_ROUTES
    assert "rk_grid.tasks.build_knowledge_graph" in celery_app.tasks
