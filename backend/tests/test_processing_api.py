import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints.ingestion import get_ingestion_service
from app.api.v1.endpoints.processing import get_processing_service
from app.core.config import assert_safe_test_database_url, get_settings
from app.core.exceptions import AppException
from app.infrastructure.database.models import (
    Base,
    DataSourceRecord,
    DocumentChunkRecord,
    DocumentProcessingRunRecord,
    DocumentRecord,
    DocumentSectionRecord,
    IngestionJobRecord,
    WorkspaceRecord,
)
from app.infrastructure.storage.local_storage import LocalFileStorage
from app.main import app
from app.services.file_validation_service import FileValidationError
from app.services.ingestion_service import IngestionService
from app.services.processing_service import DocumentProcessingService


async def _ensure_test_tables(test_url: str) -> None:
    engine = create_async_engine(test_url, echo=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await engine.dispose()


@pytest.fixture
def processing_env(tmp_path: Path):
    settings = get_settings()
    test_url = settings.resolved_test_database_url
    assert_safe_test_database_url(settings.resolved_database_url, test_url)
    asyncio.run(_ensure_test_tables(test_url))

    upload_dir = tmp_path / "uploads"
    processed_dir = tmp_path / "processed"
    upload_storage = LocalFileStorage(upload_dir)
    processed_storage = LocalFileStorage(processed_dir)
    test_settings = settings.model_copy(
        update={
            "local_storage_path": str(upload_dir),
            "processed_storage_path": str(processed_dir),
        }
    )
    prefix = f"p5test_{uuid4().hex[:8]}"
    current_scope = {"owner": f"{prefix}_owner_a", "workspace": f"{prefix}_ws_a"}

    async def _override_ingestion() -> AsyncIterator[IngestionService]:
        engine = create_async_engine(test_url, echo=False)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                yield IngestionService(
                    session=session,
                    settings=test_settings,
                    owner_id=current_scope["owner"],
                    workspace_id=current_scope["workspace"],
                    storage=upload_storage,
                    cache=None,
                )
        finally:
            await engine.dispose()

    async def _override_processing() -> AsyncIterator[DocumentProcessingService]:
        engine = create_async_engine(test_url, echo=False)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with factory() as session:
                try:
                    yield DocumentProcessingService(
                        session=session,
                        settings=test_settings,
                        owner_id=current_scope["owner"],
                        workspace_id=current_scope["workspace"],
                        storage=upload_storage,
                        processed_storage=processed_storage,
                    )
                except FileValidationError as exc:
                    raise AppException(message=exc.message, code=exc.code, status_code=400) from exc
        finally:
            await engine.dispose()

    app.dependency_overrides[get_ingestion_service] = _override_ingestion
    app.dependency_overrides[get_processing_service] = _override_processing
    try:
        with TestClient(app) as client:
            yield client, current_scope, prefix
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_processing_service, None)

        async def _cleanup() -> None:
            engine = create_async_engine(test_url, echo=False)
            try:
                async with engine.begin() as conn:
                    for model in (
                        DocumentChunkRecord,
                        DocumentSectionRecord,
                        DocumentProcessingRunRecord,
                        IngestionJobRecord,
                        DocumentRecord,
                        DataSourceRecord,
                        WorkspaceRecord,
                    ):
                        await conn.execute(delete(model).where(model.owner_id.like(f"{prefix}%")))
            finally:
                await engine.dispose()

        asyncio.run(_cleanup())


def test_process_reprocess_and_workspace_isolation(processing_env) -> None:
    client, scope, prefix = processing_env

    # 1. Ingest a TXT document with structured paragraphs
    upload = client.post(
        "/api/v1/ingestion/upload",
        files={
            "file": (
                "intelligence.txt",
                b"Overview paragraph for the cognitive grid platform.\n\nSecond paragraph with more details and structured content.",
                "text/plain",
            )
        },
    )
    assert upload.status_code == 201
    doc_id = upload.json()["document"]["id"]

    # Unprocessed document returns 404 on content/structure
    assert client.get(f"/api/v1/processing/documents/{doc_id}/content").status_code == 404
    assert client.get(f"/api/v1/processing/documents/{doc_id}/structure").status_code == 404

    # 2. Process document
    proc = client.post(f"/api/v1/processing/documents/{doc_id}/process", json={})
    assert proc.status_code == 200
    run_data = proc.json()
    assert run_data["status"] == "completed"
    assert run_data["section_count"] == 2
    assert run_data["chunk_count"] >= 1
    assert run_data["word_count"] > 10

    # 3. Verify content, structure, chunks, and single chunk
    content = client.get(f"/api/v1/processing/documents/{doc_id}/content")
    assert content.status_code == 200
    assert "Overview paragraph" in content.json()["full_text"]

    structure = client.get(f"/api/v1/processing/documents/{doc_id}/structure")
    assert structure.status_code == 200
    assert structure.json()["total_sections"] == 2

    chunks = client.get(f"/api/v1/processing/documents/{doc_id}/chunks")
    assert chunks.status_code == 200
    chunk_items = chunks.json()["items"]
    assert len(chunk_items) == run_data["chunk_count"]
    first_chunk_id = chunk_items[0]["id"]
    single = client.get(f"/api/v1/processing/documents/{doc_id}/chunks/{first_chunk_id}")
    assert single.status_code == 200
    assert single.json()["provenance_json"]["document_id"] == doc_id

    # 4. Reprocess safely — total_runs increments, no duplicate chunks/sections
    reproc = client.post(f"/api/v1/processing/documents/{doc_id}/reprocess", json={"chunk_size": 500})
    assert reproc.status_code == 200
    status_res = client.get(f"/api/v1/processing/documents/{doc_id}/status")
    assert status_res.status_code == 200
    assert status_res.json()["total_runs"] == 2
    assert client.get(f"/api/v1/processing/documents/{doc_id}/structure").json()["total_sections"] == 2
    assert client.get(f"/api/v1/processing/documents/{doc_id}/chunks").json()["total"] == reproc.json()["chunk_count"]

    # 5. Workspace isolation: Workspace B cannot access Workspace A processing data
    scope["owner"] = f"{prefix}_owner_b"
    scope["workspace"] = f"{prefix}_ws_b"
    assert client.get(f"/api/v1/processing/documents/{doc_id}/status").status_code == 404
    assert client.get(f"/api/v1/processing/documents/{doc_id}/content").status_code == 404
    assert client.get(f"/api/v1/processing/documents/{doc_id}/chunks").status_code == 404
