import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, NotFoundException
from app.core.logging import get_logger
from app.infrastructure.database.models import (
    DocumentChunkRecord,
    DocumentProcessingRunRecord,
    DocumentSectionRecord,
)
from app.infrastructure.storage.local_storage import LocalFileStorage
from app.repositories.document_repository import DocumentRepository
from app.repositories.processing_repository import ProcessingRepository
from app.schemas.processing import (
    DocumentChunkListResponse,
    DocumentChunkResponse,
    DocumentContentResponse,
    DocumentSectionResponse,
    DocumentStructureResponse,
    ProcessDocumentRequest,
    ProcessingMetadataStatsResponse,
    ProcessingRunResponse,
)
from app.services.extraction import (
    DocumentExtractionError,
    ExtractorRegistry,
    SemanticChunker,
    build_default_extractor_registry,
)
from app.services.extraction.normalizer import count_words, detect_language_hint
from app.services.file_validation_service import validate_scope_identifier

logger = get_logger(__name__)
PROCESSOR_VERSION = "1.0.0"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


class DocumentProcessingService:
    """Orchestrates Phase 5 extraction, normalization, metadata, chunking, and persistence."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        storage: LocalFileStorage | None = None,
        processed_storage: LocalFileStorage | None = None,
        registry: ExtractorRegistry | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._storage = storage or LocalFileStorage(settings.local_storage_dir)
        self._processed_storage = processed_storage or LocalFileStorage(settings.processed_storage_dir)
        self._registry = registry or build_default_extractor_registry()
        self._documents = DocumentRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._processing = ProcessingRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)

    async def process_document(
        self,
        document_id: str,
        options: ProcessDocumentRequest | None = None,
    ) -> ProcessingRunResponse:
        doc = await self._documents.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")

        file_format = (doc.file_format or Path(doc.filename).suffix.lstrip(".")).lower()
        chunk_size = (options.chunk_size if options and options.chunk_size else None) or self._settings.default_chunk_size_chars
        chunk_overlap = (
            options.chunk_overlap
            if options and options.chunk_overlap is not None
            else self._settings.default_chunk_overlap_chars
        )
        min_chunk_size = (
            options.min_chunk_size
            if options and options.min_chunk_size is not None
            else self._settings.min_chunk_size_chars
        )

        run_id = _new_id("proc")
        started_at = _utc_now()
        t0 = time.monotonic()

        run = DocumentProcessingRunRecord(
            id=run_id,
            document_id=doc.id,
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            status="processing",
            file_format=file_format,
            processor_version=PROCESSOR_VERSION,
            started_at=started_at,
        )
        await self._processing.add_run(run)
        await self._documents.update_status(doc.id, status="processing", error_message=None)

        try:
            stored_name = Path(doc.storage_path).name
            content = self._storage.read_bytes(
                owner_id=self._owner_id,
                workspace_id=self._workspace_id,
                filename=stored_name,
            )

            extractor = self._registry.get(file_format)
            extraction = await asyncio.wait_for(
                asyncio.to_thread(
                    extractor.extract,
                    content,
                    filename=doc.filename,
                    max_rows_per_sheet=self._settings.max_extracted_rows_per_sheet,
                ),
                timeout=self._settings.max_processing_timeout_seconds,
            )

            # Build section ORM records and preserve ordering
            section_pairs = []
            section_records: list[DocumentSectionRecord] = []
            full_text_parts: list[str] = []
            for sec in extraction.sections:
                sec_id = _new_id("sec")
                section_pairs.append((sec_id, sec))
                chars = len(sec.content_text)
                words = count_words(sec.content_text)
                if sec.content_text:
                    full_text_parts.append(sec.content_text)
                section_records.append(
                    DocumentSectionRecord(
                        id=sec_id,
                        processing_run_id=run_id,
                        document_id=doc.id,
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        section_order=sec.section_order,
                        section_type=sec.section_type,
                        heading=sec.heading[:512] if sec.heading else None,
                        level=sec.level,
                        page_number=sec.page_number,
                        sheet_name=sec.sheet_name[:255] if sec.sheet_name else None,
                        row_start=sec.row_start,
                        row_end=sec.row_end,
                        content_text=sec.content_text,
                        structured_json=sec.structured_json,
                        char_count=chars,
                        word_count=words,
                    )
                )

            full_text = "\n\n".join(full_text_parts)
            total_chars = len(full_text)
            total_words = count_words(full_text)
            is_empty = total_chars == 0
            language = extraction.metadata.language or detect_language_hint(full_text)

            # Generate semantic-aware chunks (no embeddings in Phase 5)
            chunker = SemanticChunker(
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                min_chunk_size=min_chunk_size,
            )
            generated_chunks = chunker.chunk(
                document_id=doc.id,
                filename=doc.filename,
                file_format=file_format,
                sections=section_pairs,
            )
            chunk_records = [
                DocumentChunkRecord(
                    id=chk.id,
                    processing_run_id=run_id,
                    document_id=doc.id,
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    chunk_index=chk.chunk_index,
                    chunk_type=chk.chunk_type,
                    heading=chk.heading[:512] if chk.heading else None,
                    content_text=chk.content_text,
                    char_count=chk.char_count,
                    word_count=chk.word_count,
                    page_number=chk.page_number,
                    sheet_name=chk.sheet_name[:255] if chk.sheet_name else None,
                    row_start=chk.row_start,
                    row_end=chk.row_end,
                    section_ids_json=chk.section_ids,
                    provenance_json=chk.provenance,
                )
                for chk in generated_chunks
            ]

            # Save raw extracted audit snapshot on D: drive (never touches original file)
            artifact_payload = {
                "document_id": doc.id,
                "processing_run_id": run_id,
                "processor_version": PROCESSOR_VERSION,
                "file_format": file_format,
                "warnings": extraction.warnings,
                "sections": [
                    {
                        "order": s.section_order,
                        "type": s.section_type,
                        "heading": s.heading,
                        "page_number": s.page_number,
                        "sheet_name": s.sheet_name,
                        "content_text": s.content_text,
                    }
                    for s in extraction.sections
                ],
            }
            stored_artifact = self._processed_storage.save_bytes(
                owner_id=self._owner_id,
                workspace_id=self._workspace_id,
                filename=f"{doc.id}_{run_id}.json",
                content=json.dumps(artifact_payload, ensure_ascii=False).encode("utf-8"),
            )

            await self._processing.replace_sections_and_chunks(
                document_id=doc.id,
                sections=section_records,
                chunks=chunk_records,
            )

            duration_ms = int((time.monotonic() - t0) * 1000)
            warnings = list(extraction.warnings)
            if is_empty and not any("empty" in w.lower() or "no extractable" in w.lower() for w in warnings):
                warnings.append("Document produced no extractable text content.")

            final_status = "completed_with_warnings" if warnings else "completed"
            doc_status = "processed_with_warnings" if warnings else "processed"

            run.status = final_status
            run.title = extraction.metadata.title
            run.author = extraction.metadata.author
            run.subject = extraction.metadata.subject
            run.language = language
            run.source_created_at = extraction.metadata.source_created_at
            run.source_modified_at = extraction.metadata.source_modified_at
            run.page_count = extraction.metadata.page_count
            run.word_count = total_words
            run.char_count = total_chars
            run.paragraph_count = extraction.metadata.paragraph_count
            run.table_count = extraction.metadata.table_count
            run.sheet_count = extraction.metadata.sheet_count
            run.section_count = len(section_records)
            run.chunk_count = len(chunk_records)
            run.ocr_required = extraction.metadata.ocr_required
            run.is_empty_content = is_empty
            run.warnings_json = warnings
            run.stats_json = {
                **extraction.raw_stats,
                "chunk_size": chunk_size,
                "chunk_overlap": chunk_overlap,
                "min_chunk_size": min_chunk_size,
            }
            run.metadata_json = dict(extraction.metadata.extra)
            run.raw_artifact_path = stored_artifact.relative_path
            run.processing_duration_ms = duration_ms
            run.completed_at = _utc_now()

            await self._documents.update_status(doc.id, status=doc_status, error_message=None)
            await self._session.commit()
            await self._session.refresh(run)

            logger.info(
                "Processed document %s (run=%s, status=%s, sections=%d, chunks=%d, ms=%d)",
                doc.id,
                run_id,
                final_status,
                len(section_records),
                len(chunk_records),
                duration_ms,
            )
            return ProcessingRunResponse.model_validate(run)

        except (DocumentExtractionError, asyncio.TimeoutError) as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            if isinstance(exc, asyncio.TimeoutError):
                err_code = "PROCESSING_TIMEOUT"
                err_msg = f"Document processing exceeded {self._settings.max_processing_timeout_seconds}s timeout."
            else:
                err_code = exc.code
                err_msg = exc.message

            run.status = "failed"
            run.error_code = err_code
            run.error_message = err_msg
            run.processing_duration_ms = duration_ms
            run.completed_at = _utc_now()
            await self._documents.update_status(doc.id, status="processing_failed", error_message=err_msg)
            await self._session.commit()
            await self._session.refresh(run)
            logger.warning("Processing failed for %s (%s): %s", doc.id, err_code, err_msg)
            return ProcessingRunResponse.model_validate(run)

        except Exception as exc:
            await self._session.rollback()
            logger.exception("Unexpected processing failure for %s: %s", doc.id, type(exc).__name__)
            raise AppException(
                message="Unexpected error while processing document.",
                code="PROCESSING_ERROR",
                status_code=500,
            ) from exc

    async def get_status(self, document_id: str) -> ProcessingMetadataStatsResponse:
        doc = await self._documents.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        latest = await self._processing.get_latest_run(document_id)
        total_runs = await self._processing.count_runs(document_id)
        return ProcessingMetadataStatsResponse(
            document_id=doc.id,
            latest_run=ProcessingRunResponse.model_validate(latest) if latest else None,
            total_runs=total_runs,
        )

    async def get_content(self, document_id: str) -> DocumentContentResponse:
        doc = await self._documents.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        latest = await self._processing.get_latest_run(document_id)
        if latest is None:
            raise NotFoundException(f"Document '{document_id}' has not been processed yet.")
        sections = await self._processing.list_sections(document_id)
        full_text = "\n\n".join(s.content_text for s in sections if s.content_text)
        return DocumentContentResponse(
            document_id=doc.id,
            processing_run_id=latest.id,
            status=latest.status,
            file_format=latest.file_format,
            full_text=full_text,
            section_count=len(sections),
            word_count=latest.word_count,
            char_count=latest.char_count,
            warnings=list(latest.warnings_json or []),
        )

    async def get_structure(
        self,
        document_id: str,
        *,
        section_type: str | None = None,
        page_number: int | None = None,
        sheet_name: str | None = None,
    ) -> DocumentStructureResponse:
        doc = await self._documents.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        latest = await self._processing.get_latest_run(document_id)
        if latest is None:
            raise NotFoundException(f"Document '{document_id}' has not been processed yet.")
        sections = await self._processing.list_sections(
            document_id,
            section_type=section_type,
            page_number=page_number,
            sheet_name=sheet_name,
        )
        return DocumentStructureResponse(
            document_id=doc.id,
            processing_run_id=latest.id,
            title=latest.title,
            sections=[DocumentSectionResponse.model_validate(s) for s in sections],
            total_sections=len(sections),
        )

    async def list_chunks(
        self,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> DocumentChunkListResponse:
        doc = await self._documents.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        items = await self._processing.list_chunks(document_id, limit=limit, offset=offset)
        total = await self._processing.count_chunks(document_id)
        return DocumentChunkListResponse(
            document_id=doc.id,
            items=[DocumentChunkResponse.model_validate(c) for c in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_chunk(self, document_id: str, chunk_id: str) -> DocumentChunkResponse:
        doc = await self._documents.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        chunk = await self._processing.get_chunk(document_id, chunk_id)
        if chunk is None:
            raise NotFoundException(f"Chunk '{chunk_id}' not found for document '{document_id}'.")
        return DocumentChunkResponse.model_validate(chunk)
