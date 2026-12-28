from dataclasses import dataclass, field
import hashlib
from typing import Any

from app.services.extraction.models import ExtractedSection
from app.services.extraction.normalizer import count_words


@dataclass
class GeneratedChunk:
    """Semantic-aware content chunk with stable ID and full source provenance."""

    id: str
    chunk_index: int
    chunk_type: str  # text, table, record, mixed
    heading: str | None
    content_text: str
    char_count: int
    word_count: int
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    section_ids: list[str] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)


def _stable_chunk_id(document_id: str, chunk_index: int, content_text: str) -> str:
    digest = hashlib.sha256(f"{document_id}:{chunk_index}:{content_text}".encode("utf-8")).hexdigest()
    return f"chk_{digest[:24]}"


def _split_long_text(text: str, *, chunk_size: int, overlap: int) -> list[str]:
    if len(text) <= chunk_size:
        return [text]
    pieces: list[str] = []
    start = 0
    total = len(text)
    safe_overlap = min(overlap, max(0, chunk_size // 3))

    while start < total:
        end = min(start + chunk_size, total)
        if end < total:
            # Prefer breaking on newline, sentence end, or whitespace
            cut = text.rfind("\n", start + chunk_size // 2, end)
            if cut == -1:
                cut = text.rfind(". ", start + chunk_size // 2, end)
                if cut != -1:
                    cut += 1
            if cut == -1:
                cut = text.rfind(" ", start + chunk_size // 2, end)
            if cut > start:
                end = cut
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= total:
            break
        start = max(end - safe_overlap, start + 1)
    return pieces


class SemanticChunker:
    """Structure-aware chunker preserving headings, tables, and full provenance."""

    def __init__(
        self,
        *,
        chunk_size: int = 1000,
        chunk_overlap: int = 150,
        min_chunk_size: int = 120,
    ) -> None:
        self._chunk_size = max(200, chunk_size)
        self._chunk_overlap = max(0, min(chunk_overlap, self._chunk_size // 2))
        self._min_chunk_size = max(0, min(min_chunk_size, self._chunk_size // 2))

    def chunk(
        self,
        *,
        document_id: str,
        filename: str,
        file_format: str,
        sections: list[tuple[str, ExtractedSection]],
    ) -> list[GeneratedChunk]:
        chunks: list[GeneratedChunk] = []
        buffer_parts: list[str] = []
        buffer_section_ids: list[str] = []
        buffer_heading: str | None = None
        buffer_page: int | None = None
        buffer_sheet: str | None = None
        buffer_row_start: int | None = None
        buffer_row_end: int | None = None
        buffer_types: set[str] = set()

        def emit_chunk(text: str, ctype: str, heading: str | None, page: int | None, sheet: str | None, rstart: int | None, rend: int | None, sec_ids: list[str]) -> None:
            cleaned = text.strip()
            if not cleaned:
                return
            idx = len(chunks)
            chunks.append(
                GeneratedChunk(
                    id=_stable_chunk_id(document_id, idx, cleaned),
                    chunk_index=idx,
                    chunk_type=ctype,
                    heading=heading,
                    content_text=cleaned,
                    char_count=len(cleaned),
                    word_count=count_words(cleaned),
                    page_number=page,
                    sheet_name=sheet,
                    row_start=rstart,
                    row_end=rend,
                    section_ids=list(sec_ids),
                    provenance={
                        "document_id": document_id,
                        "filename": filename,
                        "file_format": file_format,
                        "heading": heading,
                        "page_number": page,
                        "sheet_name": sheet,
                        "row_start": rstart,
                        "row_end": rend,
                        "section_ids": list(sec_ids),
                    },
                )
            )

        def flush_buffer() -> None:
            nonlocal buffer_parts, buffer_section_ids, buffer_heading, buffer_page, buffer_sheet, buffer_row_start, buffer_row_end, buffer_types
            if not buffer_parts:
                return
            combined = "\n\n".join(buffer_parts)
            ctype = "text" if buffer_types <= {"heading", "paragraph", "list", "page", "section"} else "mixed"
            emit_chunk(combined, ctype, buffer_heading, buffer_page, buffer_sheet, buffer_row_start, buffer_row_end, buffer_section_ids)
            buffer_parts = []
            buffer_section_ids = []
            buffer_heading = None
            buffer_page = None
            buffer_sheet = None
            buffer_row_start = None
            buffer_row_end = None
            buffer_types = set()

        for sec_id, sec in sections:
            text = sec.content_text.strip()
            if not text:
                continue

            # Keep tables, sheets, and records as self-contained structured chunks
            if sec.section_type in {"table", "sheet", "record"}:
                flush_buffer()
                ctype = "record" if sec.section_type == "record" else "table"
                if len(text) <= self._chunk_size * 2:
                    emit_chunk(text, ctype, sec.heading, sec.page_number, sec.sheet_name, sec.row_start, sec.row_end, [sec_id])
                else:
                    for piece in _split_long_text(text, chunk_size=self._chunk_size, overlap=self._chunk_overlap):
                        emit_chunk(piece, ctype, sec.heading, sec.page_number, sec.sheet_name, sec.row_start, sec.row_end, [sec_id])
                continue

            # Heading starts a new logical group if existing buffer is substantial
            if sec.section_type == "heading" and buffer_parts:
                current_len = sum(len(p) for p in buffer_parts)
                if current_len >= self._min_chunk_size:
                    flush_buffer()

            # Oversized single section splits with overlap
            if len(text) > self._chunk_size:
                flush_buffer()
                heading_prefix = f"{sec.heading}\n\n" if sec.heading and not text.startswith(sec.heading) else ""
                for piece in _split_long_text(heading_prefix + text, chunk_size=self._chunk_size, overlap=self._chunk_overlap):
                    emit_chunk(piece, "text", sec.heading, sec.page_number, sec.sheet_name, sec.row_start, sec.row_end, [sec_id])
                continue

            projected_len = sum(len(p) for p in buffer_parts) + len(text) + (2 if buffer_parts else 0)
            if buffer_parts and projected_len > self._chunk_size:
                flush_buffer()

            if not buffer_parts:
                buffer_heading = sec.heading
                buffer_page = sec.page_number
                buffer_sheet = sec.sheet_name
                buffer_row_start = sec.row_start
                buffer_row_end = sec.row_end
            else:
                if sec.row_end is not None:
                    buffer_row_end = sec.row_end

            buffer_parts.append(text)
            buffer_section_ids.append(sec_id)
            buffer_types.add(sec.section_type)

        flush_buffer()
        return chunks
