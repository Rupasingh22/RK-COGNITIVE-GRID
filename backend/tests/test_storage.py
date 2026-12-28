from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import assert_safe_test_database_url
from app.infrastructure.database.models import Base, DocumentRecord, WorkspaceRecord
from app.infrastructure.database.neo4j_store import Neo4jGraphStore
from app.infrastructure.database.qdrant_store import QdrantVectorStore
from app.infrastructure.database.redis_store import RedisCacheStore
from app.infrastructure.storage.local_storage import LocalFileStorage


def test_local_storage_roundtrip_and_isolation(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    assert storage.is_ready()

    stored = storage.save_bytes(
        owner_id="owner_a",
        workspace_id="ws_1",
        filename="sample.txt",
        content=b"hello cognitive grid",
    )
    assert stored.size_bytes == 20
    assert stored.relative_path == "owner_a/ws_1/sample.txt"
    assert storage.read_bytes(owner_id="owner_a", workspace_id="ws_1", filename="sample.txt") == b"hello cognitive grid"

    # Cross-workspace isolation
    assert not storage.delete_file(owner_id="owner_b", workspace_id="ws_1", filename="sample.txt")
    assert storage.delete_file(owner_id="owner_a", workspace_id="ws_1", filename="sample.txt")
    assert not storage.delete_file(owner_id="owner_a", workspace_id="ws_1", filename="sample.txt")


def test_local_storage_rejects_invalid_segments(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.save_bytes(
            owner_id="../evil",
            workspace_id="ws_1",
            filename="sample.txt",
            content=b"blocked",
        )


def test_test_database_safety_guard() -> None:
    dev = "postgresql+asyncpg://rk_grid_app:pw@127.0.0.1:5432/rk_cognitive_grid"
    test = "postgresql+asyncpg://rk_grid_app:pw@127.0.0.1:5432/rk_cognitive_grid_test"

    assert_safe_test_database_url(dev, test)

    with pytest.raises(RuntimeError):
        assert_safe_test_database_url(dev, dev)

    with pytest.raises(RuntimeError):
        assert_safe_test_database_url(
            dev,
            "postgresql+asyncpg://rk_grid_app:pw@127.0.0.1:5432/other_db",
        )


def test_sqlalchemy_models_registered() -> None:
    assert "workspaces" in Base.metadata.tables
    assert "documents" in Base.metadata.tables
    assert WorkspaceRecord.__tablename__ == "workspaces"
    assert DocumentRecord.__tablename__ == "documents"


def test_storage_adapters_instantiate_lazily() -> None:
    neo = Neo4jGraphStore("bolt://127.0.0.1:7687", "neo4j", "placeholder")
    redis = RedisCacheStore("redis://127.0.0.1:6379/0")
    qdrant = QdrantVectorStore("http://127.0.0.1:6333")
    assert neo is not None
    assert redis is not None
    assert qdrant is not None


def test_storage_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/health/storage")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in {"ready", "degraded"}
    names = {item["name"] for item in data["services"]}
    assert {"local_storage", "postgresql", "neo4j", "redis", "qdrant"} == names
