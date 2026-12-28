from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, NotFoundException
from app.infrastructure.database.models import (
    MultimodalAssetRecord,
    MultimodalContentRecord,
    MultimodalProcessingJobRecord,
    MultimodalSegmentRecord,
)
from app.repositories.document_repository import DocumentRepository
from app.repositories.multimodal_repository import MultimodalRepository
from app.schemas.multimodal import (
    MultimodalAssetResponse,
    MultimodalContentResponse,
    MultimodalJobResponse,
    MultimodalSegmentResponse,
)
from app.services.file_validation_service import validate_scope_identifier
from app.services.multimodal.media_detector import detect_and_validate_media
from app.services.multimodal.metadata_extractor import (
    extract_audio_metadata,
    extract_image_metadata,
    extract_video_metadata,
)
from app.services.multimodal.models import MediaType
from app.services.multimodal.providers import (
    CapabilityUnavailableError,
    detect_multimodal_capabilities,
    get_ocr_provider,
    get_transcription_provider,
    get_vision_provider,
)
from app.services.multimodal.table_extractor import (
    extract_tables_from_csv,
    extract_tables_from_docx,
    extract_tables_from_xlsx,
)
from app.services.multimodal.video_processor import (
    extract_video_frames,
    ffmpeg_is_available,
    probe_video_metadata,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MultimodalService:
    """Orchestrates Phase 10 multimodal detection, metadata, OCR, table, audio, and video processing."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._repo = MultimodalRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)
        self._docs = DocumentRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)

    def get_capabilities(self) -> dict[str, Any]:
        return detect_multimodal_capabilities(self._settings)

    def get_providers(self) -> dict[str, Any]:
        caps = self.get_capabilities()
        return {
            "ocr": {"provider": caps["ocr_provider"], "available": caps["ocr_available"]},
            "vision": {"provider": caps["vision_provider"], "available": caps["vision_available"]},
            "transcription": {
                "provider": caps["transcription_provider"],
                "available": caps["transcription_available"],
            },
            "video_frames": {"tool": "ffmpeg", "available": caps["ffmpeg_available"]},
        }

    def get_config(self) -> dict[str, Any]:
        return {
            "ocr_provider": self._settings.ocr_provider,
            "vision_provider": self._settings.vision_provider,
            "transcription_provider": self._settings.transcription_provider,
            "max_image_pixels": self._settings.multimodal_max_image_pixels,
            "max_audio_seconds": self._settings.multimodal_max_audio_seconds,
            "max_video_seconds": self._settings.multimodal_max_video_seconds,
            "max_video_frames": self._settings.multimodal_max_video_frames,
            "frame_interval_seconds": self._settings.multimodal_frame_interval_seconds,
        }

    async def process_document(self, document_id: str, *, rebuild: bool = False) -> MultimodalJobResponse:
        t0 = time.monotonic()
        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")

        file_path = Path(doc.storage_path)
        if not file_path.exists():
            raise NotFoundException("Source file not found on storage.")

        data = file_path.read_bytes()
        detected = detect_and_validate_media(doc.filename, data[:64])

        job = MultimodalProcessingJobRecord(
            id=f"mmjob_{uuid4().hex}",
            document_id=document_id,
            workspace_id=self._workspace_id,
            owner_id=self._owner_id,
            media_type=detected.media_type.value,
            status="running",
            stage="validating",
            progress_percent=10,
            started_at=_utc_now(),
        )
        await self._repo.add_job(job)
        if rebuild:
            await self._repo.clear_document_outputs(document_id)
        await self._session.flush()

        warnings: list[str] = []
        provider_summary: dict[str, Any] = {"detected_format": detected.detected_format}

        if not detected.is_valid:
            job.status = "failed"
            job.stage = "validation_failed"
            job.error_message = detected.error or "Unsupported or invalid media file."
            job.completed_at = _utc_now()
            job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
            await self._session.commit()
            return MultimodalJobResponse.model_validate(job)

        job.stage = "extracting"
        job.progress_percent = 40

        if detected.media_type == MediaType.IMAGE:
            meta = extract_image_metadata(data, max_pixels=self._settings.multimodal_max_image_pixels)
            await self._repo.add_content(
                MultimodalContentRecord(
                    id=f"mmc_{uuid4().hex}",
                    document_id=document_id,
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    media_type="image",
                    content_type="image_metadata",
                    metadata_json=meta,
                    source_reference=doc.filename,
                    provider_name="native_header",
                    provider_version="1.0.0",
                    extraction_status="completed",
                )
            )
            ocr = get_ocr_provider(self._settings)
            if ocr.is_available() and not meta.get("decompression_bomb_risk"):
                try:
                    ocr_res = await ocr.extract_text(data)
                    provider_summary["ocr"] = ocr.provider_name
                    await self._repo.add_content(
                        MultimodalContentRecord(
                            id=f"mmc_{uuid4().hex}",
                            document_id=document_id,
                            workspace_id=self._workspace_id,
                            owner_id=self._owner_id,
                            media_type="image",
                            content_type="ocr_text",
                            extracted_text=ocr_res["text"],
                            metadata_json={"language": ocr_res["language"], "confidence": ocr_res["confidence"]},
                            source_reference=doc.filename,
                            provider_name=ocr.provider_name,
                            provider_version=ocr.provider_version,
                            extraction_status="completed",
                        )
                    )
                except CapabilityUnavailableError as exc:
                    warnings.append(str(exc))
            else:
                warnings.append("OCR provider unavailable; image metadata extracted only.")
                provider_summary["ocr"] = "unavailable"

            vision = get_vision_provider(self._settings)
            if vision.is_available() and not meta.get("decompression_bomb_risk"):
                try:
                    mime = f"image/{detected.detected_format}" if detected.detected_format != "jpg" else "image/jpeg"
                    vis_res = await vision.describe_image(data, mime_type=mime)
                    provider_summary["vision"] = vis_res["provider"]
                    await self._repo.add_content(
                        MultimodalContentRecord(
                            id=f"mmc_{uuid4().hex}",
                            document_id=document_id,
                            workspace_id=self._workspace_id,
                            owner_id=self._owner_id,
                            media_type="image",
                            content_type="vision_description",
                            extracted_text=vis_res["description"],
                            metadata_json={"model": vis_res["model"], "provider": vis_res["provider"]},
                            source_reference=doc.filename,
                            provider_name=vis_res["provider"],
                            provider_version=vis_res["model"],
                            extraction_status="completed",
                        )
                    )
                except CapabilityUnavailableError as exc:
                    warnings.append(str(exc))
                    provider_summary["vision"] = "error"
            else:
                warnings.append("Vision provider unavailable; no visual description generated.")
                provider_summary["vision"] = "unavailable"

        elif detected.media_type == MediaType.AUDIO:
            meta = extract_audio_metadata(data, detected.detected_format)
            await self._repo.add_content(
                MultimodalContentRecord(
                    id=f"mmc_{uuid4().hex}",
                    document_id=document_id,
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    media_type="audio",
                    content_type="audio_metadata",
                    metadata_json=meta,
                    source_reference=doc.filename,
                    provider_name="native_header",
                    provider_version="1.0.0",
                    extraction_status="completed",
                )
            )
            transcriber = get_transcription_provider(self._settings)
            if transcriber.is_available():
                try:
                    tr_res = await transcriber.transcribe(str(file_path))
                    provider_summary["transcription"] = transcriber.provider_name
                    await self._repo.add_content(
                        MultimodalContentRecord(
                            id=f"mmc_{uuid4().hex}",
                            document_id=document_id,
                            workspace_id=self._workspace_id,
                            owner_id=self._owner_id,
                            media_type="audio",
                            content_type="transcript",
                            extracted_text=tr_res["text"],
                            metadata_json={
                                "language": tr_res.get("language"),
                                "duration_ms": tr_res.get("duration_ms"),
                                "segment_count": len(tr_res.get("segments") or []),
                            },
                            source_reference=doc.filename,
                            provider_name=transcriber.provider_name,
                            provider_version=self._settings.transcription_model_name,
                            extraction_status="completed",
                        )
                    )
                    for idx, seg in enumerate(tr_res.get("segments") or [], start=1):
                        await self._repo.add_segment(
                            MultimodalSegmentRecord(
                                id=f"mmseg_{uuid4().hex}",
                                document_id=document_id,
                                workspace_id=self._workspace_id,
                                owner_id=self._owner_id,
                                segment_order=idx,
                                segment_type="transcript",
                                text_content=seg.get("text"),
                                language=tr_res.get("language"),
                                timestamp_start_ms=seg.get("start_ms"),
                                timestamp_end_ms=seg.get("end_ms"),
                                provider_name=transcriber.provider_name,
                                metadata_json={},
                            )
                        )
                except Exception as exc:
                    warnings.append(f"Transcription warning: {type(exc).__name__}: {exc}")
                    provider_summary["transcription"] = "error"
            else:
                warnings.append("Transcription provider unavailable; audio metadata extracted only.")
                provider_summary["transcription"] = "unavailable"

        elif detected.media_type == MediaType.VIDEO:
            meta = extract_video_metadata(data, detected.detected_format)
            try:
                probed = await probe_video_metadata(
                    file_path, ffprobe_cmd=self._settings.ffprobe_cmd
                )
                meta = {**meta, **probed}
                provider_summary["ffprobe"] = "available"
            except CapabilityUnavailableError:
                provider_summary["ffprobe"] = "unavailable"

            await self._repo.add_content(
                MultimodalContentRecord(
                    id=f"mmc_{uuid4().hex}",
                    document_id=document_id,
                    workspace_id=self._workspace_id,
                    owner_id=self._owner_id,
                    media_type="video",
                    content_type="video_metadata",
                    metadata_json=meta,
                    source_reference=doc.filename,
                    provider_name="ffprobe" if provider_summary.get("ffprobe") == "available" else "native_header",
                    provider_version="1.0.0",
                    extraction_status="completed",
                )
            )
            if ffmpeg_is_available(self._settings.ffmpeg_cmd):
                try:
                    frames_dir = Path(self._settings.multimodal_storage_path) / "frames" / document_id
                    frames = await extract_video_frames(
                        file_path,
                        frames_dir,
                        interval_seconds=self._settings.multimodal_frame_interval_seconds,
                        max_frames=self._settings.multimodal_max_video_frames,
                        ffmpeg_cmd=self._settings.ffmpeg_cmd,
                    )
                    for fr in frames:
                        asset_id = f"mmast_{uuid4().hex}"
                        await self._repo.add_asset(
                            MultimodalAssetRecord(
                                id=asset_id,
                                document_id=document_id,
                                workspace_id=self._workspace_id,
                                owner_id=self._owner_id,
                                asset_type="frame",
                                storage_key=fr["path"],
                                content_type=fr["content_type"],
                                size_bytes=fr["size_bytes"],
                                sha256_hash=fr["sha256_hash"],
                                timestamp_ms=fr["timestamp_ms"],
                                frame_number=fr["frame_number"],
                                metadata_json={"filename": fr["filename"]},
                            )
                        )
                        await self._repo.add_segment(
                            MultimodalSegmentRecord(
                                id=f"mmseg_{uuid4().hex}",
                                document_id=document_id,
                                workspace_id=self._workspace_id,
                                owner_id=self._owner_id,
                                segment_order=fr["frame_number"],
                                segment_type="frame",
                                timestamp_start_ms=fr["timestamp_ms"],
                                frame_number=fr["frame_number"],
                                asset_id=asset_id,
                                provider_name="ffmpeg",
                                metadata_json={"filename": fr["filename"]},
                            )
                        )
                    provider_summary["ffmpeg"] = "extracted"
                    provider_summary["frames_extracted"] = len(frames)
                except CapabilityUnavailableError as exc:
                    warnings.append(str(exc))
                    provider_summary["ffmpeg"] = "error"
            else:
                warnings.append("FFmpeg unavailable; video container metadata extracted only.")
                provider_summary["ffmpeg"] = "unavailable"

        elif detected.media_type == MediaType.DOCUMENT:
            tables: list[dict[str, Any]] = []
            try:
                if detected.extension == "csv":
                    tables = extract_tables_from_csv(data)
                elif detected.extension == "xlsx":
                    tables = extract_tables_from_xlsx(data)
                elif detected.extension == "docx":
                    tables = extract_tables_from_docx(data)
            except Exception as exc:
                warnings.append(f"Table extraction warning: {type(exc).__name__}")

            for tbl in tables:
                await self._repo.add_content(
                    MultimodalContentRecord(
                        id=f"mmc_{uuid4().hex}",
                        document_id=document_id,
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        media_type="document",
                        content_type="table",
                        structured_content_json=tbl,
                        sheet_name=tbl.get("sheet_name"),
                        source_reference=doc.filename,
                        provider_name="native_office",
                        provider_version="1.0.0",
                        extraction_status="completed",
                    )
                )
            provider_summary["tables_extracted"] = len(tables)

        job.provider_summary_json = provider_summary
        job.warnings_json = warnings
        job.status = "completed_with_warnings" if warnings else "completed"
        job.stage = "completed"
        job.progress_percent = 100
        job.completed_at = _utc_now()
        job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
        await self._session.commit()
        await self._session.refresh(job)
        return MultimodalJobResponse.model_validate(job)

    async def get_document_status(self, document_id: str) -> dict[str, Any]:
        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            raise NotFoundException(f"Document '{document_id}' not found.")
        latest = await self._repo.get_latest_job_for_document(document_id)
        return {
            "document_id": document_id,
            "latest_job": MultimodalJobResponse.model_validate(latest).model_dump() if latest else None,
        }

    async def get_document_content(
        self, document_id: str, *, content_type: str | None = None
    ) -> list[MultimodalContentResponse]:
        items = await self._repo.list_content(document_id, content_type=content_type)
        return [MultimodalContentResponse.model_validate(i) for i in items]

    async def get_document_assets(self, document_id: str) -> list[MultimodalAssetResponse]:
        items = await self._repo.list_assets(document_id)
        return [MultimodalAssetResponse.model_validate(i) for i in items]

    async def get_document_segments(
        self, document_id: str, *, segment_type: str | None = None
    ) -> list[MultimodalSegmentResponse]:
        items = await self._repo.list_segments(document_id, segment_type=segment_type)
        return [MultimodalSegmentResponse.model_validate(i) for i in items]

    async def list_jobs(
        self, *, status: str | None = None, media_type: str | None = None, limit: int = 50
    ) -> list[MultimodalJobResponse]:
        items = await self._repo.list_jobs(status=status, media_type=media_type, limit=limit)
        return [MultimodalJobResponse.model_validate(j) for j in items]

    async def get_job(self, job_id: str) -> MultimodalJobResponse:
        job = await self._repo.get_job(job_id)
        if job is None:
            raise NotFoundException(f"Multimodal job '{job_id}' not found.")
        return MultimodalJobResponse.model_validate(job)

    async def retry_job(self, job_id: str) -> MultimodalJobResponse:
        job = await self._repo.get_job(job_id)
        if job is None:
            raise NotFoundException(f"Multimodal job '{job_id}' not found.")
        if job.status not in {"failed", "completed_with_warnings"}:
            raise AppException(
                message=f"Job cannot be retried in status '{job.status}'.",
                code="JOB_NOT_RETRYABLE",
                status_code=409,
            )
        return await self.process_document(job.document_id, rebuild=True)

    async def cancel_job(self, job_id: str) -> MultimodalJobResponse:
        job = await self._repo.get_job(job_id)
        if job is None:
            raise NotFoundException(f"Multimodal job '{job_id}' not found.")
        job.cancel_requested = True
        if job.status == "queued":
            job.status = "cancelled"
        await self._session.commit()
        await self._session.refresh(job)
        return MultimodalJobResponse.model_validate(job)

    async def get_analytics(self) -> dict[str, Any]:
        return {
            "workspace_id": self._workspace_id,
            **(await self._repo.get_analytics()),
            "capabilities": self.get_capabilities(),
        }
