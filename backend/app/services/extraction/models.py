from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class DocumentExtractionError(Exception):
    """Raised when a document cannot be safely extracted."""

    def __init__(self, message: str, *, code: str = "EXTRACTION_FAILED") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class ExtractedSection:
    """Common structured representation of an extracted document element."""

    section_order: int
    section_type: str  # page, heading, paragraph, table, list, sheet, record, section
    content_text: str
    heading: str | None = None
    level: int | None = None
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    structured_json: dict[str, Any] | None = None


@dataclass
class ExtractedMetadata:
    """Normalized metadata captured directly from the source document (never invented)."""

    title: str | None = None
    author: str | None = None
    subject: str | None = None
    language: str | None = None
    source_created_at: str | None = None
    source_modified_at: str | None = None
    page_count: int = 0
    paragraph_count: int = 0
    table_count: int = 0
    sheet_count: int = 0
    ocr_required: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractionResult:
    """Complete output of a format-specific extractor before chunking."""

    file_format: str
    sections: list[ExtractedSection]
    metadata: ExtractedMetadata
    warnings: list[str] = field(default_factory=list)
    raw_stats: dict[str, Any] = field(default_factory=dict)


class DocumentExtractor(ABC):
    """Extensible interface for format-specific document extraction adapters."""

    file_format: str

    @abstractmethod
    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        """Extract structured sections, metadata, and warnings from raw file bytes."""
