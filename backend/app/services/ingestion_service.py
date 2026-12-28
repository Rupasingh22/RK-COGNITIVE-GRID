from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, NotFoundException
from app.core.logging import get_logger
from app.infrastructure.database.models import (
    DataSourceRecord,
    DocumentRecord,
    IngestionJobRecord,
)
from app.infrastructure.database.redis_store import RedisCacheStore
from app.infrastructure.storage.local_storage import LocalFileStorage
from app.repositories.data_source_repository import DataSourceRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.ingestion_job_repository import IngestionJobRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.ingestion import (
    BatchIngestionUploadResponse,
    DataSourceCreate,
    DataSourceListResponse,
    DataSourceResponse,
    DocumentListResponse,
    DocumentResponse,
    IngestionJobListResponse,
    IngestionJobResponse,
    IngestionRetryResponse,
    IngestionStatsResponse,
    IngestionUploadResult,
)
from app.services.file_validation_service import (
    FileValidationError,
    FileValidationService,
    validate_scope_identifier,
)

logger = get_logger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


class IngestionService:
    """Orchestrates validation, deduplication, storage, metadata, and job tracking."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        validator: FileValidationService | None = None,
        storage: LocalFileStorage | None = None,
        cache: RedisCacheStore | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._validator = validator or FileValidationService(
            max_upload_size_bytes=settings.max_upload_size_bytes
        )
        self._storage = storage or LocalFileStorage(settings.local_storage_dir)
        self._cache = cache

        self._workspaces = WorkspaceRepository(session)
        self._sources = DataSourceRepository(
            session, owner_id=self._owner_id, workspace_id=self._workspace_id
        )
        self._documents = DocumentRepository(
            session, owner_id=self._owner_id, workspace_id=self._workspace_id
        )
        self._jobs = IngestionJobRepository(
            session, owner_id=self._owner_id, workspace_id=self._workspace_id
        )

    async def _sync_job_cache(self, job_id: str, status: str) -> None:
        if self._cache is None:
            return
        try:
            await self._cache.set_job_status(
                workspace_id=self._workspace_id,
                job_id=job_id,
                status=status,
                ttl_seconds=3600,
            )
        except Exception as exc:
            logger.warning("Redis job status sync skipped for %s: %s", job_id, type(exc).__name__)

    async def _ensure_scope(self) -> None:
        try:
            await self._workspaces.ensure_workspace(
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
            )
        except PermissionError as exc:
            raise AppException(
                message="Workspace access denied for this owner.",
                code="WORKSPACE_FORBIDDEN",
                status_code=403,
            ) from exc

    async def register_source(self, payload: DataSourceCreate) -> DataSourceResponse:
        await self._ensure_scope()
        source = DataSourceRecord(
            id=_new_id("src"),
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            name=payload.name.strip(),
            source_type=payload.source_type,
            description=payload.description.strip() if payload.description else None,
            config_json=dict(payload.config or {}),
            status="active",
        )
        created = await self._sources.add(source)
        await self._session.commit()
        logger.info(
            "Registered data source %s (type=%s, workspace=%s)",
            created.id,
            created.source_type,
            self._workspace_id,
        )
        return DataSourceResponse.model_validate(created)

    async def list_sources(self, *, limit: int = 100, offset: int = 0) -> DataSourceListResponse:
        items = await self._sources.list_all(limit=limit, offset=offset)
        total = await self._sources.count()
        return DataSourceListResponse(
            items=[DataSourceResponse.model_validate(item) for item in items],
            total=total,
        )

    async def _validate_source_id(self, source_id: str | None) -> str | None:
        if not source_id:
            return None
        source = await self._sources.get_by_id(source_id)
        if source is None:
            raise NotFoundException(f"Data source '{source_id}' not found in this workspace.")
        return source.id

    async def ingest_bytes(
        self,
        *,
        filename: str | None,
        content: bytes,
        source_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> IngestionUploadResult:
        """Execute the full single-file ingestion lifecycle."""
        await self._ensure_scope()
        resolved_source_id = await self._validate_source_id(source_id)

        job_id = _new_id("job")
        started_at = _utc_now()
        safe_display_name = (filename or "unnamed")[:512]
        job = IngestionJobRecord(
            id=job_id,
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            source_id=resolved_source_id,
            original_filename=safe_display_name,
            status="processing",
            stage="received",
            is_duplicate=False,
            attempt_count=1,
            max_attempts=self._settings.max_ingestion_retry_attempts,
            started_at=started_at,
        )
        await self._jobs.add(job)
        await self._sync_job_cache(job_id, "processing")

        stored_filename: str | None = None
        try:
            # Stage 1: Validate extension, size, filename, and content signature
            validated = self._validator.validate(filename=filename, content=content)
            job.original_filename = validated.original_filename
            job.stage = "validated"

            # Stage 2: Duplicate detection by content checksum within workspace/owner
            existing = await self._documents.get_by_checksum(validated.checksum_sha256)
            if existing is not None:
                completed_at = _utc_now()
                await self._jobs.update_state(
                    job_id,
                    status="completed",
                    stage="duplicate",
                    document_id=existing.id,
                    is_duplicate=True,
                    completed_at=completed_at,
                )
                await self._session.commit()
                await self._sync_job_cache(job_id, "completed")
                logger.info(
                    "Duplicate file detected (job=%s, existing_doc=%s, workspace=%s)",
                    job_id,
                    existing.id,
                    self._workspace_id,
                )
                return IngestionUploadResult(
                    accepted=True,
                    is_duplicate=True,
                    message="Duplicate file detected; existing document preserved.",
                    job=IngestionJobResponse.model_validate(job),
                    document=DocumentResponse.model_validate(existing),
                )

            # Stage 3: Store original file using unique safe storage filename (no overwrite)
            document_id = _new_id("doc")
            stored_filename = f"{document_id}{validated.extension}"
            stored = self._storage.save_bytes(
                owner_id=self._owner_id,
                workspace_id=self._workspace_id,
                filename=stored_filename,
                content=content,
            )
            job.stage = "stored"

            # Stage 4: Register document metadata
            doc_metadata: dict[str, Any] = {
                "extension": validated.extension,
                "validation": validated.validation_metadata,
            }
            if metadata:
                doc_metadata["custom"] = dict(metadata)

            document = DocumentRecord(
                id=document_id,
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                source_id=resolved_source_id,
                filename=validated.original_filename,
                file_format=validated.file_format,
                content_type=validated.detected_mime_type,
                size_bytes=stored.size_bytes,
                checksum_sha256=stored.checksum_sha256,
                storage_path=stored.relative_path,
                status="ingested",
                latest_job_id=job_id,
                metadata_json=doc_metadata,
            )
            created_doc = await self._documents.add(document)

            # Stage 5: Mark job completed
            completed_at = _utc_now()
            await self._jobs.update_state(
                job_id,
                status="completed",
                stage="registered",
                document_id=created_doc.id,
                is_duplicate=False,
                completed_at=completed_at,
            )
            await self._session.commit()
            await self._sync_job_cache(job_id, "completed")
            logger.info(
                "Ingested document %s (format=%s, size=%d, job=%s, workspace=%s)",
                created_doc.id,
                created_doc.file_format,
                created_doc.size_bytes,
                job_id,
                self._workspace_id,
            )
            return IngestionUploadResult(
                accepted=True,
                is_duplicate=False,
                message="Document ingested successfully.",
                job=IngestionJobResponse.model_validate(job),
                document=DocumentResponse.model_validate(created_doc),
            )

        except FileValidationError as exc:
            await self._jobs.update_state(
                job_id,
                status="failed",
                stage="failed",
                error_code=exc.code,
                error_message=exc.message,
                completed_at=_utc_now(),
            )
            await self._session.commit()
            await self._sync_job_cache(job_id, "failed")
            logger.warning(
                "Ingestion validation failed (job=%s, code=%s, workspace=%s)",
                job_id,
                exc.code,
                self._workspace_id,
            )
            return IngestionUploadResult(
                accepted=False,
                is_duplicate=False,
                message=exc.message,
                job=IngestionJobResponse.model_validate(job),
                document=None,
                error_code=exc.code,
                error_message=exc.message,
            )

        except Exception as exc:
            # Clean up newly written file only if DB registration failed
            if stored_filename:
                try:
                    self._storage.delete_file(
                        owner_id=self._owner_id,
                        workspace_id=self._workspace_id,
                        filename=stored_filename,
                    )
                except OSError:
                    pass
            error_msg = "Internal error while storing or registering document."
            await self._session.rollback()
            # Record failed job cleanly in a fresh transaction
            await self._ensure_scope()
            failed_job = IngestionJobRecord(
                id=job_id,
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                source_id=resolved_source_id,
                original_filename=safe_display_name,
                status="failed",
                stage="failed",
                is_duplicate=False,
                attempt_count=1,
                max_attempts=self._settings.max_ingestion_retry_attempts,
                error_code="INGESTION_ERROR",
                error_message=error_msg,
                started_at=started_at,
                completed_at=_utc_now(),
            )
            await self._jobs.add(failed_job)
            await self._session.commit()
            await self._sync_job_cache(job_id, "failed")
            logger.exception("Unexpected ingestion failure (job=%s): %s", job_id, type(exc).__name__)
            return IngestionUploadResult(
                accepted=False,
                is_duplicate=False,
                message=error_msg,
                job=IngestionJobResponse.model_validate(failed_job),
                document=None,
                error_code="INGESTION_ERROR",
                error_message=error_msg,
            )

    async def ingest_batch(
        self,
        *,
        files: Sequence[tuple[str | None, bytes]],
        source_id: str | None = None,
    ) -> BatchIngestionUploadResponse:
        if not files:
            raise AppException(
                message="At least one file is required.",
                code="EMPTY_BATCH",
                status_code=400,
            )
        if len(files) > self._settings.max_batch_upload_files:
            raise AppException(
                message=f"Batch upload exceeds maximum of {self._settings.max_batch_upload_files} files.",
                code="BATCH_TOO_LARGE",
                status_code=400,
            )
        if source_id:
            await self._ensure_scope()
            await self._validate_source_id(source_id)

        results: list[IngestionUploadResult] = []
        succeeded = 0
        duplicates = 0
        failed = 0
        for fname, content in files:
            outcome = await self.ingest_bytes(
                filename=fname,
                content=content,
                source_id=source_id,
            )
            results.append(outcome)
            if not outcome.accepted:
                failed += 1
            elif outcome.is_duplicate:
                duplicates += 1
            else:
                succeeded += 1

        return BatchIngestionUploadResponse(
            total_files=len(files),
            succeeded=succeeded,
            duplicates=duplicates,
            failed=failed,
            results=results,
        )

    async def list_documents(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        file_format: str | None = None,
        source_id: str | None = None,
    ) -> DocumentListResponse:
        items = await self._documents.list_all(
            limit=limit,
            offset=offset,
            status=status,
            file_format=file_format,
            source_id=source_id,
        )
        total = await self._documents.count(
            status=status,
            file_format=file_format,
            source_id=source_id,
        )
        return DocumentListResponse(
            items=[DocumentResponse.model_validate(item) for item in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_document(self, document_id: str) -> DocumentResponse:
        doc = await self._documents.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        return DocumentResponse.model_validate(doc)

    async def list_jobs(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> IngestionJobListResponse:
        items = await self._jobs.list_all(limit=limit, offset=offset, status=status)
        total = await self._jobs.count(status=status)
        return IngestionJobListResponse(
            items=[IngestionJobResponse.model_validate(item) for item in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_job(self, job_id: str) -> IngestionJobResponse:
        job = await self._jobs.get_by_id(job_id)
        if job is None:
            raise NotFoundException(f"Ingestion job '{job_id}' not found.")
        return IngestionJobResponse.model_validate(job)

    async def retry_job(self, job_id: str) -> IngestionRetryResponse:
        """Safely retry a failed ingestion job linked to a stored document."""
        job = await self._jobs.get_by_id(job_id)
        if job is None:
            raise NotFoundException(f"Ingestion job '{job_id}' not found.")
        if job.status != "failed":
            raise AppException(
                message=f"Only failed jobs can be retried (current status: {job.status}).",
                code="JOB_NOT_RETRYABLE",
                status_code=409,
            )
        if job.attempt_count >= job.max_attempts:
            raise AppException(
                message=f"Maximum retry attempts ({job.max_attempts}) reached for job '{job_id}'.",
                code="MAX_RETRIES_EXCEEDED",
                status_code=409,
            )

        next_attempt = job.attempt_count + 1
        started_at = _utc_now()
        await self._jobs.update_state(
            job_id,
            status="processing",
            stage="retrying",
            started_at=started_at,
            attempt_count=next_attempt,
        )
        await self._sync_job_cache(job_id, "processing")

        if not job.document_id:
            msg = "Original file was not persisted due to validation failure; please re-upload a valid file."
            await self._jobs.update_state(
                job_id,
                status="failed",
                stage="failed",
                error_code="SOURCE_FILE_MISSING",
                error_message=msg,
                completed_at=_utc_now(),
                attempt_count=next_attempt,
            )
            await self._session.commit()
            await self._sync_job_cache(job_id, "failed")
            return IngestionRetryResponse(
                job=IngestionJobResponse.model_validate(job),
                document=None,
                message=msg,
            )

        doc = await self._documents.get_by_id(job.document_id)
        if doc is None:
            msg = "Linked document record could not be found."
            await self._jobs.update_state(
                job_id,
                status="failed",
                stage="failed",
                error_code="DOCUMENT_NOT_FOUND",
                error_message=msg,
                completed_at=_utc_now(),
                attempt_count=next_attempt,
            )
            await self._session.commit()
            await self._sync_job_cache(job_id, "failed")
            return IngestionRetryResponse(
                job=IngestionJobResponse.model_validate(job),
                document=None,
                message=msg,
            )

        try:
            stored_name = Path(doc.storage_path).name
            content = self._storage.read_bytes(
                owner_id=self._owner_id,
                workspace_id=self._workspace_id,
                filename=stored_name,
            )
            self._validator.validate(filename=doc.filename, content=content)
            await self._documents.update_status(
                doc.id,
                status="ingested",
                error_message=None,
                latest_job_id=job.id,
            )
            await self._jobs.update_state(
                job_id,
                status="completed",
                stage="registered",
                document_id=doc.id,
                completed_at=_utc_now(),
                attempt_count=next_attempt,
            )
            await self._session.commit()
            await self._sync_job_cache(job_id, "completed")
            return IngestionRetryResponse(
                job=IngestionJobResponse.model_validate(job),
                document=DocumentResponse.model_validate(doc),
                message="Ingestion job retried and completed successfully.",
            )
        except Exception as exc:
            err_msg = exc.message if isinstance(exc, FileValidationError) else "Stored file could not be re-validated."
            err_code = exc.code if isinstance(exc, FileValidationError) else "RETRY_FAILED"
            await self._documents.update_status(
                doc.id,
                status="failed",
                error_message=err_msg,
                latest_job_id=job.id,
            )
            await self._jobs.update_state(
                job_id,
                status="failed",
                stage="failed",
                error_code=err_code,
                error_message=err_msg,
                completed_at=_utc_now(),
                attempt_count=next_attempt,
            )
            await self._session.commit()
            await self._sync_job_cache(job_id, "failed")
            return IngestionRetryResponse(
                job=IngestionJobResponse.model_validate(job),
                document=DocumentResponse.model_validate(doc),
                message=err_msg,
            )

    async def get_stats(self) -> IngestionStatsResponse:
        total_docs = await self._documents.count()
        total_sources = await self._sources.count()
        total_size = await self._documents.total_size_bytes()
        docs_by_format = await self._documents.count_by_format()
        docs_by_status = await self._documents.count_by_status()
        jobs_by_status = await self._jobs.count_by_status()
        duplicate_jobs = await self._jobs.count_duplicates()
        return IngestionStatsResponse(
            workspace_id=self._workspace_id,
            total_documents=total_docs,
            total_sources=total_sources,
            total_size_bytes=total_size,
            documents_by_format=docs_by_format,
            documents_by_status=docs_by_status,
            jobs_by_status=jobs_by_status,
            duplicate_jobs=duplicate_jobs,
            supported_formats=self._validator.supported_formats,
            max_upload_size_bytes=self._settings.max_upload_size_bytes,
            max_batch_upload_files=self._settings.max_batch_upload_files,
        )
