from datetime import datetime, timezone
import hashlib
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from qdrant_client.models import PointStruct
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.infrastructure.ai.interfaces import EmbeddingProvider
from app.infrastructure.database.models import (
    ChunkEmbeddingMetaRecord,
    EmbeddingJobRecord,
)
from app.infrastructure.database.qdrant_store import QdrantVectorStore
from app.repositories.document_repository import DocumentRepository
from app.repositories.processing_repository import ProcessingRepository
from app.repositories.search_repository import SearchRepository
from app.services.search.embedding_provider import (
    EmbeddingProviderError,
    build_embedding_provider,
    get_provider_metadata,
)

logger = get_logger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def deterministic_vector_id(chunk_id: str, owner_id: str, workspace_id: str) -> str:
    """Stable UUIDv5 string compatible with Qdrant point IDs."""
    return str(uuid5(NAMESPACE_URL, f"rk-grid:{owner_id}:{workspace_id}:{chunk_id}"))


def content_sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


class EmbeddingGenerationService:
    """Manages incremental, idempotent batch chunk embedding into Qdrant."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
        provider: EmbeddingProvider | None = None,
        qdrant_store: QdrantVectorStore | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = owner_id
        self._workspace_id = workspace_id
        self._provider = provider or build_embedding_provider(settings)
        self._qdrant = qdrant_store or (
            QdrantVectorStore(
                url=settings.qdrant_url,
                api_key=settings.qdrant_api_key,
                default_collection=settings.qdrant_default_collection,
            )
            if settings.qdrant_configured
            else None
        )
        self._docs = DocumentRepository(session, owner_id=owner_id, workspace_id=workspace_id)
        self._proc = ProcessingRepository(session, owner_id=owner_id, workspace_id=workspace_id)
        self._repo = SearchRepository(session, owner_id=owner_id, workspace_id=workspace_id)

    async def embed_document(
        self,
        document_id: str,
        *,
        job_id: str | None = None,
        rebuild: bool = False,
    ) -> EmbeddingJobRecord:
        t0 = time.monotonic()
        now = _utc_now()
        meta = get_provider_metadata(self._provider)
        model_name = str(meta["model_name"])
        version = str(meta["version"])
        dims = int(meta["dimensions"])
        collection = self._settings.qdrant_default_collection

        job = await self._repo.get_embedding_job(job_id) if job_id else None
        if job is None:
            job = EmbeddingJobRecord(
                id=job_id or f"embjob_{uuid4().hex}",
                document_id=document_id,
                workspace_id=self._workspace_id,
                owner_id=self._owner_id,
                embedding_model=model_name,
                embedding_version=version,
                vector_dimensions=dims,
                collection_name=collection,
                status="running",
                started_at=now,
            )
            await self._repo.add_embedding_job(job)
        else:
            job.status = "running"
            job.attempt_count = (job.attempt_count or 0) + 1
            job.started_at = job.started_at or now
            job.error_message = None
        await self._session.flush()

        doc = await self._docs.get_by_id(document_id)
        if doc is None:
            job.status = "failed"
            job.error_message = f"Document '{document_id}' not found."
            job.completed_at = _utc_now()
            job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
            await self._session.commit()
            return job

        chunks = await self._proc.list_chunks(document_id, limit=1000, offset=0)
        job.total_chunks = len(chunks)
        if not chunks:
            job.status = "completed"
            job.progress_percent = 100
            job.completed_at = _utc_now()
            job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
            await self._session.commit()
            return job

        existing_meta = {m.chunk_id: m for m in await self._repo.list_chunk_embedding_meta(document_id)}
        to_embed = []
        skipped = 0
        for chk in chunks:
            text = (chk.content_text or "").strip()
            if not text:
                skipped += 1
                continue
            digest = content_sha256(text)
            prev = existing_meta.get(chk.id)
            if (
                not rebuild
                and prev is not None
                and prev.content_sha256 == digest
                and prev.embedding_model == model_name
                and prev.embedding_version == version
                and prev.vector_dimensions == dims
                and prev.synced_to_qdrant
            ):
                skipped += 1
                continue
            to_embed.append((chk, text, digest))

        job.skipped_chunks = skipped
        if not to_embed:
            job.status = "completed"
            job.progress_percent = 100
            job.completed_at = _utc_now()
            job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
            await self._session.commit()
            return job

        batch_size = max(1, min(int(self._settings.embedding_batch_size), 128))
        processed = 0
        failed = 0
        synced_ok = True
        sync_error: str | None = None

        # Ensure collection exists before upserting (safe compatibility check)
        if self._qdrant is not None:
            try:
                if rebuild:
                    await self._qdrant.delete_by_document(
                        document_id=document_id,
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        collection_name=collection,
                    )
                await self._qdrant.ensure_collection(vector_size=dims, collection_name=collection)
            except ValueError as exc:
                # Dimension mismatch — never mix incompatible embeddings in same collection
                job.status = "failed"
                job.error_message = str(exc)
                job.completed_at = _utc_now()
                job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
                await self._session.commit()
                return job
            except Exception as exc:
                synced_ok = False
                sync_error = f"Qdrant unavailable ({type(exc).__name__}); vectors could not be synced."
                logger.warning("Qdrant prepare failed for %s: %s", document_id, type(exc).__name__)

        for start in range(0, len(to_embed), batch_size):
            batch = to_embed[start : start + batch_size]
            texts = [item[1] for item in batch]
            try:
                vectors = await self._provider.embed_texts(texts)
            except EmbeddingProviderError as exc:
                failed += len(batch)
                sync_error = str(exc)
                continue

            points: list[PointStruct] = []
            for (chk, _text, digest), vec in zip(batch, vectors):
                vid = deterministic_vector_id(chk.id, self._owner_id, self._workspace_id)
                payload = {
                    "owner_id": self._owner_id,
                    "workspace_id": self._workspace_id,
                    "document_id": document_id,
                    "chunk_id": chk.id,
                    "section_ids": list(chk.section_ids_json or []),
                    "chunk_type": chk.chunk_type,
                    "file_format": (doc.file_format or "").lower(),
                    "source_type": "file_upload",
                    "page_number": chk.page_number,
                    "sheet_name": chk.sheet_name,
                    "heading": chk.heading,
                    "embedding_model": model_name,
                    "embedding_version": version,
                    "created_at": _utc_now().isoformat(),
                }
                points.append(PointStruct(id=vid, vector=vec, payload=payload))

            qdrant_batch_ok = False
            if self._qdrant is not None and synced_ok:
                try:
                    await self._qdrant.upsert_vectors(points=points, collection_name=collection)
                    qdrant_batch_ok = True
                except Exception as exc:
                    synced_ok = False
                    sync_error = f"Qdrant upsert failed ({type(exc).__name__})."
                    logger.warning("Qdrant upsert failed for %s: %s", document_id, type(exc).__name__)

            for (chk, _text, digest), pt in zip(batch, points):
                prev = existing_meta.get(chk.id)
                if prev is not None:
                    prev.vector_id = str(pt.id)
                    prev.collection_name = collection
                    prev.embedding_model = model_name
                    prev.embedding_version = version
                    prev.vector_dimensions = dims
                    prev.content_sha256 = digest
                    prev.synced_to_qdrant = qdrant_batch_ok
                else:
                    rec = ChunkEmbeddingMetaRecord(
                        chunk_id=chk.id,
                        document_id=document_id,
                        workspace_id=self._workspace_id,
                        owner_id=self._owner_id,
                        vector_id=str(pt.id),
                        collection_name=collection,
                        embedding_model=model_name,
                        embedding_version=version,
                        vector_dimensions=dims,
                        content_sha256=digest,
                        synced_to_qdrant=qdrant_batch_ok,
                    )
                    self._session.add(rec)
                processed += 1

            job.processed_chunks = processed
            job.failed_chunks = failed
            job.progress_percent = min(
                100, int(((processed + skipped + failed) / max(1, len(chunks))) * 100)
            )
            await self._session.flush()

        job.processed_chunks = processed
        job.failed_chunks = failed
        job.progress_percent = 100 if failed == 0 else job.progress_percent
        job.error_message = sync_error
        if failed == len(to_embed):
            job.status = "failed"
        elif failed > 0 or not synced_ok:
            job.status = "completed_partial"
        else:
            job.status = "completed"
        job.completed_at = _utc_now()
        job.execution_duration_ms = int((time.monotonic() - t0) * 1000)
        await self._session.commit()
        await self._session.refresh(job)
        return job
