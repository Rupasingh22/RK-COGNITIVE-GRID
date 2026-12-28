from collections.abc import AsyncIterator
import io
from pathlib import Path
from uuid import uuid4
import zipfile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.endpoints.ingestion import get_ingestion_service
from app.core.config import assert_safe_test_database_url, get_settings
from app.infrastructure.database.models import (
    Base,
    DataSourceRecord,
    DocumentRecord,
    IngestionJobRecord,
    WorkspaceRecord,
)
from app.infrastructure.storage.local_storage import LocalFileStorage
from app.main import app
from app.services.file_validation_service import FileValidationError
from app.services.ingestion_service import IngestionService


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


async def _ensure_test_schema(test_url: str) -> None:
    engine = create_async_engine(test_url, echo=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # Safely ensure Phase 4 nullable columns exist on pre-existing test documents table
            for ddl in (
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_id VARCHAR(64)",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS file_format VARCHAR(16)",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS latest_job_id VARCHAR(64)",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS metadata_json JSON",
            ):
                await conn.execute(text(ddl))
    finally:
        await engine.dispose()


@pytest.fixture
def ingestion_env(tmp_path: Path):
    """Provides an isolated TestClient backed by rk_cognitive_grid_test and tmp storage."""
    import asyncio

    settings = get_settings()
    test_url = settings.resolved_test_database_url
    assert_safe_test_database_url(settings.resolved_database_url, test_url)
    asyncio.run(_ensure_test_schema(test_url))

    test_settings = settings.model_copy(
        update={
            "local_storage_path": str(tmp_path),
            "max_upload_size_bytes": 1024 * 64,  # 64 KB for size tests
            "max_batch_upload_files": 5,
        }
    )
    prefix = f"p4test_{uuid4().hex[:8]}"
    storage = LocalFileStorage(tmp_path)

    async def _override_service() -> AsyncIterator[IngestionService]:
        engine = create_async_engine(test_url, echo=False)
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with session_factory() as session:
                # Scope is read from module-level context holder
                owner_id, workspace_id = current_scope["owner"], current_scope["workspace"]
                try:
                    yield IngestionService(
                        session=session,
                        settings=test_settings,
                        owner_id=owner_id,
                        workspace_id=workspace_id,
                        storage=storage,
                        cache=None,
                    )
                except FileValidationError as exc:
                    from app.core.exceptions import AppException
                    raise AppException(message=exc.message, code=exc.code, status_code=400) from exc
        finally:
            await engine.dispose()

    current_scope = {"owner": f"{prefix}_owner_a", "workspace": f"{prefix}_ws_a"}
    app.dependency_overrides[get_ingestion_service] = _override_service

    try:
        with TestClient(app) as client:
            yield client, current_scope, prefix, test_url
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

        async def _cleanup() -> None:
            engine = create_async_engine(test_url, echo=False)
            try:
                async with engine.begin() as conn:
                    await conn.execute(
                        delete(IngestionJobRecord).where(IngestionJobRecord.owner_id.like(f"{prefix}%"))
                    )
                    await conn.execute(
                        delete(DocumentRecord).where(DocumentRecord.owner_id.like(f"{prefix}%"))
                    )
                    await conn.execute(
                        delete(DataSourceRecord).where(DataSourceRecord.owner_id.like(f"{prefix}%"))
                    )
                    await conn.execute(
                        delete(WorkspaceRecord).where(WorkspaceRecord.owner_id.like(f"{prefix}%"))
                    )
            finally:
                await engine.dispose()

        asyncio.run(_cleanup())


def test_full_ingestion_lifecycle_and_formats(ingestion_env) -> None:
    client, _scope, _prefix, _url = ingestion_env

    # 1. Register a data source
    src_resp = client.post(
        "/api/v1/ingestion/sources",
        json={"name": "Enterprise Docs", "source_type": "repository", "description": "Primary repo"},
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]

    list_src = client.get("/api/v1/ingestion/sources")
    assert list_src.status_code == 200
    assert list_src.json()["total"] == 1

    # 2. Single-file upload (PDF)
    pdf_resp = client.post(
        "/api/v1/ingestion/upload",
        data={"source_id": source_id},
        files={"file": ("quarterly.pdf", b"%PDF-1.7\nreport content", "application/pdf")},
    )
    assert pdf_resp.status_code == 201
    pdf_data = pdf_resp.json()
    assert pdf_data["accepted"] is True
    assert pdf_data["is_duplicate"] is False
    doc = pdf_data["document"]
    assert doc["file_format"] == "pdf"
    assert doc["source_id"] == source_id
    assert "storage_path" not in doc  # server filesystem paths never exposed
    assert pdf_data["job"]["status"] == "completed"

    # 3. Duplicate detection preserves original document
    dup_resp = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("quarterly_copy.pdf", b"%PDF-1.7\nreport content", "application/pdf")},
    )
    assert dup_resp.status_code == 201
    dup_data = dup_resp.json()
    assert dup_data["is_duplicate"] is True
    assert dup_data["document"]["id"] == doc["id"]
    assert dup_data["job"]["stage"] == "duplicate"

    # 4. Batch upload with mixed valid + invalid + duplicate
    docx_bytes = _make_zip_bytes({"word/document.xml": b"<document/>"})
    xlsx_bytes = _make_zip_bytes({"xl/workbook.xml": b"<workbook/>"})
    batch_resp = client.post(
        "/api/v1/ingestion/upload/batch",
        data={"source_id": source_id},
        files=[
            ("files", ("spec.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
            ("files", ("metrics.csv", b"k,v\na,1\nb,2", "text/csv")),
            ("files", ("sheet.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ("files", ("config.json", b'{"phase": 4}', "application/json")),
            ("files", ("bad.exe", b"nope", "application/octet-stream")),
        ],
    )
    assert batch_resp.status_code == 200
    batch = batch_resp.json()
    assert batch["total_files"] == 5
    assert batch["succeeded"] == 4
    assert batch["failed"] == 1
    assert batch["duplicates"] == 0

    # 5. Stats accuracy
    stats_resp = client.get("/api/v1/ingestion/stats")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_documents"] == 5
    assert stats["total_sources"] == 1
    assert stats["duplicate_jobs"] == 1
    assert stats["jobs_by_status"]["completed"] == 6
    assert stats["jobs_by_status"]["failed"] == 1

    # 6. Retry a completed job returns 409
    retry_completed = client.post(f"/api/v1/ingestion/jobs/{pdf_data['job']['id']}/retry")
    assert retry_completed.status_code == 409

    # 7. Retry a validation-failed job without stored file records attempt safely
    failed_job_id = [r["job"]["id"] for r in batch["results"] if not r["accepted"]][0]
    retry_failed = client.post(f"/api/v1/ingestion/jobs/{failed_job_id}/retry")
    assert retry_failed.status_code == 200
    assert retry_failed.json()["job"]["status"] == "failed"
    assert retry_failed.json()["job"]["attempt_count"] == 2
    assert retry_failed.json()["job"]["error_code"] == "SOURCE_FILE_MISSING"


def test_file_size_and_workspace_isolation(ingestion_env) -> None:
    client, scope, prefix, _url = ingestion_env

    # Oversized upload rejected with 413
    big_resp = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("huge.txt", b"a" * (1024 * 65), "text/plain")},
    )
    assert big_resp.status_code == 413

    # Upload a valid doc into workspace A
    ok_resp = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("alpha.txt", b"workspace alpha data", "text/plain")},
    )
    assert ok_resp.status_code == 201
    doc_a_id = ok_resp.json()["document"]["id"]
    job_a_id = ok_resp.json()["job"]["id"]

    # Switch to workspace B (different owner & workspace)
    scope["owner"] = f"{prefix}_owner_b"
    scope["workspace"] = f"{prefix}_ws_b"

    docs_b = client.get("/api/v1/ingestion/documents")
    assert docs_b.status_code == 200
    assert docs_b.json()["total"] == 0

    assert client.get(f"/api/v1/ingestion/documents/{doc_a_id}").status_code == 404
    assert client.get(f"/api/v1/ingestion/jobs/{job_a_id}").status_code == 404

    # Same content in workspace B is NOT considered duplicate of workspace A
    same_in_b = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("alpha.txt", b"workspace alpha data", "text/plain")},
    )
    assert same_in_b.status_code == 201
    assert same_in_b.json()["is_duplicate"] is False
    assert same_in_b.json()["document"]["id"] != doc_a_id
