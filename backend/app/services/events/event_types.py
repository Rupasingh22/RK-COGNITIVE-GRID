from enum import Enum


class EventCategory(str, Enum):
    INGESTION = "ingestion"
    PROCESSING = "processing"
    DISTRIBUTED = "distributed"
    KNOWLEDGE_GRAPH = "knowledge_graph"
    SEARCH = "search"
    RAG = "rag"
    MULTIMODAL = "multimodal"


class EventType(str, Enum):
    # Ingestion
    DOCUMENT_UPLOADED = "document.uploaded"
    DOCUMENT_VALIDATED = "document.validated"
    DOCUMENT_REJECTED = "document.rejected"
    DOCUMENT_REGISTERED = "document.registered"
    DOCUMENT_DUPLICATE_DETECTED = "document.duplicate_detected"
    INGESTION_COMPLETED = "ingestion.completed"
    INGESTION_FAILED = "ingestion.failed"

    # Processing
    DOCUMENT_PROCESSING_STARTED = "document.processing.started"
    DOCUMENT_PROCESSING_PROGRESS = "document.processing.progress"
    DOCUMENT_PROCESSING_COMPLETED = "document.processing.completed"
    DOCUMENT_PROCESSING_FAILED = "document.processing.failed"
    DOCUMENT_REPROCESSING_REQUESTED = "document.reprocessing.requested"

    # Distributed jobs
    JOB_QUEUED = "job.queued"
    JOB_STARTED = "job.started"
    JOB_PROGRESS = "job.progress"
    JOB_RETRYING = "job.retrying"
    JOB_COMPLETED = "job.completed"
    JOB_FAILED = "job.failed"
    JOB_CANCELLED = "job.cancelled"

    # Knowledge Graph
    KG_BUILD_STARTED = "knowledge_graph.build.started"
    KG_BUILD_COMPLETED = "knowledge_graph.build.completed"
    KG_ENTITY_CREATED = "knowledge_graph.entity.created"
    KG_RELATIONSHIP_CREATED = "knowledge_graph.relationship.created"
    KG_SYNC_FAILED = "knowledge_graph.sync.failed"

    # Search
    EMBEDDING_GENERATION_STARTED = "embedding.generation.started"
    EMBEDDING_GENERATION_COMPLETED = "embedding.generation.completed"
    SEARCH_INDEX_UPDATED = "search.index.updated"
    SEARCH_INDEX_FAILED = "search.index.failed"

    # RAG
    RAG_EXECUTION_STARTED = "rag.execution.started"
    RAG_RETRIEVAL_COMPLETED = "rag.retrieval.completed"
    RAG_ANSWER_GENERATED = "rag.answer.generated"
    RAG_EXECUTION_FAILED = "rag.execution.failed"
    RAG_FEEDBACK_RECEIVED = "rag.feedback.received"

    # Multimodal
    MULTIMODAL_PROCESSING_STARTED = "multimodal.processing.started"
    MULTIMODAL_OCR_COMPLETED = "multimodal.ocr.completed"
    MULTIMODAL_TRANSCRIPTION_COMPLETED = "multimodal.transcription.completed"
    MULTIMODAL_FRAME_EXTRACTED = "multimodal.frame.extracted"
    MULTIMODAL_PROCESSING_COMPLETED = "multimodal.processing.completed"
    MULTIMODAL_PROCESSING_FAILED = "multimodal.processing.failed"


def category_for_event_type(event_type: str) -> str:
    et = (event_type or "").lower()
    if et.startswith(("document.uploaded", "document.validated", "document.rejected", "document.registered", "document.duplicate", "ingestion.")):
        return EventCategory.INGESTION.value
    if et.startswith("document.processing") or et.startswith("document.reprocessing"):
        return EventCategory.PROCESSING.value
    if et.startswith("job."):
        return EventCategory.DISTRIBUTED.value
    if et.startswith("knowledge_graph."):
        return EventCategory.KNOWLEDGE_GRAPH.value
    if et.startswith(("embedding.", "search.")):
        return EventCategory.SEARCH.value
    if et.startswith("rag."):
        return EventCategory.RAG.value
    if et.startswith("multimodal."):
        return EventCategory.MULTIMODAL.value
    return EventCategory.PROCESSING.value


def severity_for_event_type(event_type: str) -> str:
    et = (event_type or "").lower()
    if et.endswith((".failed", ".rejected")):
        return "error"
    if et.endswith((".retrying", ".cancelled", ".duplicate_detected")):
        return "warning"
    if et.endswith((".completed", ".generated", ".updated", ".registered")):
        return "success"
    return "info"


ALL_EVENT_CATEGORIES = [c.value for c in EventCategory]
