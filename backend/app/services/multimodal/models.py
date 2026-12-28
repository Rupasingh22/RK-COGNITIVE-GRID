from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class MediaType(str, Enum):
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    DOCUMENT = "document"
    UNKNOWN = "unknown"


SUPPORTED_IMAGE_EXTS = frozenset({"png", "jpg", "jpeg", "webp", "tiff", "tif", "bmp"})
SUPPORTED_AUDIO_EXTS = frozenset({"wav", "mp3", "m4a", "flac", "ogg", "aac"})
SUPPORTED_VIDEO_EXTS = frozenset({"mp4", "mov", "mkv", "webm"})
SUPPORTED_DOCUMENT_EXTS = frozenset({"pdf", "docx", "xlsx", "xls", "csv", "txt", "json"})


@dataclass(slots=True)
class DetectedMedia:
    media_type: MediaType
    detected_format: str
    extension: str
    signature_matched: bool
    is_valid: bool
    error: str | None = None


@dataclass(slots=True)
class ExtractionOutput:
    content_type: str
    extracted_text: str | None = None
    structured_content: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    page_number: int | None = None
    sheet_name: str | None = None
    timestamp_start_ms: int | None = None
    timestamp_end_ms: int | None = None
    frame_number: int | None = None
    bounding_box: dict[str, Any] | None = None
    provider_name: str = "native"
    provider_version: str = "1.0.0"
    extraction_status: str = "completed"
    error_details: str | None = None
