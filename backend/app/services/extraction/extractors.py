import csv
import io
import json
from typing import Any

from charset_normalizer import from_bytes
from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
import openpyxl
from pypdf import PdfReader
import xlrd

from app.services.extraction.models import (
    DocumentExtractionError,
    DocumentExtractor,
    ExtractedMetadata,
    ExtractedSection,
    ExtractionResult,
)
from app.services.extraction.normalizer import normalize_metadata_str, normalize_text


def _decode_text_safely(content: bytes) -> tuple[str, str]:
    """Decode text bytes using UTF-8 first, then charset-normalizer fallback."""
    if b"\x00" in content:
        raise DocumentExtractionError(
            "File contains binary null bytes and cannot be decoded as text.",
            code="BINARY_CONTENT",
        )
    try:
        return content.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    match = from_bytes(content).best()
    if match is None:
        raise DocumentExtractionError(
            "Unable to determine a valid text encoding for this file.",
            code="ENCODING_ERROR",
        )
    return str(match), str(match.encoding or "unknown")


def _table_rows_to_markdown(headers: list[str], rows: list[list[str]]) -> str:
    lines: list[str] = []
    if headers:
        lines.append(" | ".join(headers))
        lines.append(" | ".join("---" for _ in headers))
    for row in rows:
        lines.append(" | ".join(row))
    return "\n".join(lines)


class PdfExtractor(DocumentExtractor):
    file_format = "pdf"

    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        try:
            reader = PdfReader(io.BytesIO(content))
        except Exception as exc:
            raise DocumentExtractionError(f"Malformed or unreadable PDF: {exc}", code="MALFORMED_PDF") from exc

        meta_obj = reader.metadata
        metadata = ExtractedMetadata(
            title=normalize_metadata_str(getattr(meta_obj, "title", None)) if meta_obj else None,
            author=normalize_metadata_str(getattr(meta_obj, "author", None)) if meta_obj else None,
            subject=normalize_metadata_str(getattr(meta_obj, "subject", None)) if meta_obj else None,
            source_created_at=normalize_metadata_str(getattr(meta_obj, "creation_date", None), max_len=64)
            if meta_obj
            else None,
            source_modified_at=normalize_metadata_str(getattr(meta_obj, "modification_date", None), max_len=64)
            if meta_obj
            else None,
            page_count=len(reader.pages),
        )

        sections: list[ExtractedSection] = []
        warnings: list[str] = []
        empty_pages = 0
        low_text_pages = 0
        order = 0

        for idx, page in enumerate(reader.pages, start=1):
            try:
                raw_text = page.extract_text() or ""
            except Exception:
                warnings.append(f"Failed to extract text from page {idx}.")
                empty_pages += 1
                continue

            cleaned = normalize_text(raw_text)
            if not cleaned:
                empty_pages += 1
                warnings.append(f"Page {idx} contains no extractable text.")
                continue
            if len(cleaned) < 25:
                low_text_pages += 1

            paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
            metadata.paragraph_count += len(paragraphs) or 1
            sections.append(
                ExtractedSection(
                    section_order=order,
                    section_type="page",
                    heading=f"Page {idx}",
                    page_number=idx,
                    content_text=cleaned,
                    structured_json={"paragraph_count": len(paragraphs) or 1},
                )
            )
            order += 1

        if metadata.page_count > 0 and empty_pages == metadata.page_count:
            metadata.ocr_required = True
            warnings.append("No extractable text found in any PDF page; OCR is required (deferred to Phase 10).")
        elif metadata.page_count > 0 and (empty_pages + low_text_pages) >= max(1, int(metadata.page_count * 0.7)):
            metadata.ocr_required = True
            warnings.append("Most PDF pages are empty or text-deficient; document may be scanned and require OCR.")

        return ExtractionResult(
            file_format=self.file_format,
            sections=sections,
            metadata=metadata,
            warnings=warnings,
            raw_stats={"empty_pages": empty_pages, "low_text_pages": low_text_pages},
        )


class DocxExtractor(DocumentExtractor):
    file_format = "docx"

    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        try:
            doc = DocxDocument(io.BytesIO(content))
        except Exception as exc:
            raise DocumentExtractionError(f"Malformed or unreadable DOCX: {exc}", code="MALFORMED_DOCX") from exc

        props = doc.core_properties
        metadata = ExtractedMetadata(
            title=normalize_metadata_str(props.title),
            author=normalize_metadata_str(props.author),
            subject=normalize_metadata_str(props.subject),
            source_created_at=props.created.isoformat() if props.created else None,
            source_modified_at=props.modified.isoformat() if props.modified else None,
        )

        sections: list[ExtractedSection] = []
        warnings: list[str] = []
        current_heading: str | None = None
        order = 0

        for child in doc.element.body.iterchildren():
            if isinstance(child, CT_P):
                para = Paragraph(child, doc)
                text = normalize_text(para.text)
                if not text:
                    continue
                style_name = (para.style.name or "").lower() if para.style else ""
                if style_name.startswith("heading"):
                    level_digits = "".join(ch for ch in style_name if ch.isdigit())
                    level = int(level_digits) if level_digits else 1
                    current_heading = text[:512]
                    if not metadata.title and level == 1:
                        metadata.title = current_heading
                    sections.append(
                        ExtractedSection(
                            section_order=order,
                            section_type="heading",
                            heading=current_heading,
                            level=level,
                            content_text=text,
                        )
                    )
                    order += 1
                elif "list" in style_name:
                    metadata.paragraph_count += 1
                    sections.append(
                        ExtractedSection(
                            section_order=order,
                            section_type="list",
                            heading=current_heading,
                            content_text=text,
                        )
                    )
                    order += 1
                else:
                    metadata.paragraph_count += 1
                    sections.append(
                        ExtractedSection(
                            section_order=order,
                            section_type="paragraph",
                            heading=current_heading,
                            content_text=text,
                        )
                    )
                    order += 1
            elif isinstance(child, CT_Tbl):
                table = Table(child, doc)
                raw_rows: list[list[str]] = []
                for row in table.rows:
                    raw_rows.append([normalize_text(cell.text, preserve_line_breaks=False) for cell in row.cells])
                if not raw_rows:
                    continue
                headers = raw_rows[0]
                body_rows = raw_rows[1:]
                md = _table_rows_to_markdown(headers, body_rows)
                metadata.table_count += 1
                sections.append(
                    ExtractedSection(
                        section_order=order,
                        section_type="table",
                        heading=current_heading,
                        content_text=md,
                        row_start=1,
                        row_end=len(raw_rows),
                        structured_json={"headers": headers, "rows": body_rows[:max_rows_per_sheet]},
                    )
                )
                order += 1

        if not sections:
            warnings.append("DOCX document contained no extractable paragraphs or tables.")

        return ExtractionResult(
            file_format=self.file_format,
            sections=sections,
            metadata=metadata,
            warnings=warnings,
        )


class TxtExtractor(DocumentExtractor):
    file_format = "txt"

    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        text, encoding = _decode_text_safely(content)
        cleaned = normalize_text(text)
        metadata = ExtractedMetadata(extra={"detected_encoding": encoding})
        sections: list[ExtractedSection] = []
        warnings: list[str] = []

        if not cleaned:
            warnings.append("Text file is empty after normalization.")
            return ExtractionResult(self.file_format, sections, metadata, warnings, {"encoding": encoding})

        paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
        for order, para in enumerate(paragraphs):
            sec_type = "list" if all(line.lstrip().startswith(("-", "*", "•")) for line in para.splitlines()) else "paragraph"
            sections.append(
                ExtractedSection(
                    section_order=order,
                    section_type=sec_type,
                    content_text=para,
                )
            )
            metadata.paragraph_count += 1

        return ExtractionResult(
            file_format=self.file_format,
            sections=sections,
            metadata=metadata,
            warnings=warnings,
            raw_stats={"encoding": encoding},
        )


class CsvExtractor(DocumentExtractor):
    file_format = "csv"

    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        text, encoding = _decode_text_safely(content)
        metadata = ExtractedMetadata(extra={"detected_encoding": encoding})
        sections: list[ExtractedSection] = []
        warnings: list[str] = []

        try:
            reader = csv.reader(io.StringIO(text.replace("\r\n", "\n").replace("\r", "\n")))
            all_rows = list(reader)
        except csv.Error as exc:
            raise DocumentExtractionError(f"Malformed CSV file: {exc}", code="MALFORMED_CSV") from exc

        if not all_rows:
            warnings.append("CSV file contains no rows.")
            return ExtractionResult(self.file_format, sections, metadata, warnings)

        headers = [normalize_text(cell, preserve_line_breaks=False) for cell in all_rows[0]]
        expected_cols = len(headers)
        data_rows: list[list[str]] = []
        malformed_rows = 0

        for row_num, raw_row in enumerate(all_rows[1:], start=2):
            cleaned_row = [normalize_text(c, preserve_line_breaks=False) for c in raw_row]
            if len(cleaned_row) != expected_cols:
                malformed_rows += 1
                warnings.append(f"Row {row_num} has {len(cleaned_row)} columns (expected {expected_cols}).")
            data_rows.append(cleaned_row)

        if malformed_rows:
            metadata.extra["malformed_rows"] = malformed_rows

        metadata.table_count = 1
        truncated = len(data_rows) > max_rows_per_sheet
        if truncated:
            warnings.append(f"CSV truncated to first {max_rows_per_sheet} rows (total {len(data_rows)}).")
        kept_rows = data_rows[:max_rows_per_sheet]

        batch_size = 50
        order = 0
        if not kept_rows:
            sections.append(
                ExtractedSection(
                    section_order=0,
                    section_type="table",
                    heading="CSV Header",
                    row_start=1,
                    row_end=1,
                    content_text=_table_rows_to_markdown(headers, []),
                    structured_json={"headers": headers, "rows": []},
                )
            )
        else:
            for start in range(0, len(kept_rows), batch_size):
                chunk_rows = kept_rows[start : start + batch_size]
                row_start = start + 2
                row_end = row_start + len(chunk_rows) - 1
                sections.append(
                    ExtractedSection(
                        section_order=order,
                        section_type="table",
                        heading=f"Rows {row_start}-{row_end}",
                        row_start=row_start,
                        row_end=row_end,
                        content_text=_table_rows_to_markdown(headers, chunk_rows),
                        structured_json={"headers": headers, "rows": chunk_rows},
                    )
                )
                order += 1

        return ExtractionResult(
            file_format=self.file_format,
            sections=sections,
            metadata=metadata,
            warnings=warnings,
            raw_stats={"total_rows": len(all_rows), "column_count": expected_cols, "malformed_rows": malformed_rows},
        )


class XlsxExtractor(DocumentExtractor):
    file_format = "xlsx"

    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        try:
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise DocumentExtractionError(f"Malformed or unreadable XLSX workbook: {exc}", code="MALFORMED_XLSX") from exc

        metadata = ExtractedMetadata(
            title=normalize_metadata_str(wb.properties.title) if wb.properties else None,
            author=normalize_metadata_str(wb.properties.creator) if wb.properties else None,
            subject=normalize_metadata_str(wb.properties.subject) if wb.properties else None,
            source_created_at=wb.properties.created.isoformat() if (wb.properties and wb.properties.created) else None,
            source_modified_at=wb.properties.modified.isoformat() if (wb.properties and wb.properties.modified) else None,
            sheet_count=len(wb.sheetnames),
        )
        sections: list[ExtractedSection] = []
        warnings: list[str] = []
        order = 0

        try:
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows: list[list[str]] = []
                for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    if idx > max_rows_per_sheet + 1:
                        warnings.append(f"Sheet '{sheet_name}' truncated to first {max_rows_per_sheet} data rows.")
                        break
                    cleaned_row = [normalize_text("" if cell is None else str(cell), preserve_line_breaks=False) for cell in row]
                    if any(cleaned_row):
                        rows.append(cleaned_row)
                if not rows:
                    warnings.append(f"Sheet '{sheet_name}' is empty.")
                    continue
                headers = rows[0]
                body_rows = rows[1:]
                metadata.table_count += 1
                sections.append(
                    ExtractedSection(
                        section_order=order,
                        section_type="sheet",
                        heading=sheet_name,
                        sheet_name=sheet_name,
                        row_start=1,
                        row_end=len(rows),
                        content_text=f"Sheet: {sheet_name}\n{_table_rows_to_markdown(headers, body_rows)}",
                        structured_json={"sheet_name": sheet_name, "headers": headers, "rows": body_rows},
                    )
                )
                order += 1
        finally:
            wb.close()

        return ExtractionResult(self.file_format, sections, metadata, warnings)


class XlsExtractor(DocumentExtractor):
    file_format = "xls"

    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        try:
            wb = xlrd.open_workbook(file_contents=content)
        except Exception as exc:
            raise DocumentExtractionError(f"Malformed or unreadable XLS workbook: {exc}", code="MALFORMED_XLS") from exc

        metadata = ExtractedMetadata(sheet_count=wb.nsheets)
        sections: list[ExtractedSection] = []
        warnings: list[str] = []
        order = 0

        for sheet_name in wb.sheet_names():
            sheet = wb.sheet_by_name(sheet_name)
            if sheet.nrows == 0:
                warnings.append(f"Sheet '{sheet_name}' is empty.")
                continue
            limit = min(sheet.nrows, max_rows_per_sheet + 1)
            if sheet.nrows > limit:
                warnings.append(f"Sheet '{sheet_name}' truncated to first {max_rows_per_sheet} data rows.")
            rows: list[list[str]] = []
            for r in range(limit):
                cleaned_row = [normalize_text(str(sheet.cell_value(r, c)), preserve_line_breaks=False) for c in range(sheet.ncols)]
                if any(cleaned_row):
                    rows.append(cleaned_row)
            if not rows:
                warnings.append(f"Sheet '{sheet_name}' is empty.")
                continue
            headers = rows[0]
            body_rows = rows[1:]
            metadata.table_count += 1
            sections.append(
                ExtractedSection(
                    section_order=order,
                    section_type="sheet",
                    heading=sheet_name,
                    sheet_name=sheet_name,
                    row_start=1,
                    row_end=len(rows),
                    content_text=f"Sheet: {sheet_name}\n{_table_rows_to_markdown(headers, body_rows)}",
                    structured_json={"sheet_name": sheet_name, "headers": headers, "rows": body_rows},
                )
            )
            order += 1

        return ExtractionResult(self.file_format, sections, metadata, warnings)


class JsonExtractor(DocumentExtractor):
    file_format = "json"

    def extract(self, content: bytes, *, filename: str, max_rows_per_sheet: int = 2000) -> ExtractionResult:
        text, encoding = _decode_text_safely(content)
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DocumentExtractionError(f"Malformed JSON file: {exc.msg}", code="MALFORMED_JSON") from exc

        metadata = ExtractedMetadata(extra={"detected_encoding": encoding, "root_type": type(parsed).__name__})
        sections: list[ExtractedSection] = []
        warnings: list[str] = []
        order = 0

        if isinstance(parsed, dict):
            for key, value in parsed.items():
                pretty = json.dumps({key: value}, indent=2, ensure_ascii=False)
                sections.append(
                    ExtractedSection(
                        section_order=order,
                        section_type="record",
                        heading=str(key)[:512],
                        content_text=pretty,
                        structured_json={"key": str(key), "value": value},
                    )
                )
                order += 1
        elif isinstance(parsed, list):
            if not parsed:
                warnings.append("JSON array is empty.")
            for idx, item in enumerate(parsed[:max_rows_per_sheet], start=1):
                pretty = json.dumps(item, indent=2, ensure_ascii=False)
                sections.append(
                    ExtractedSection(
                        section_order=order,
                        section_type="record",
                        heading=f"Record {idx}",
                        row_start=idx,
                        row_end=idx,
                        content_text=pretty,
                        structured_json={"record_index": idx, "value": item},
                    )
                )
                order += 1
            if len(parsed) > max_rows_per_sheet:
                warnings.append(f"JSON array truncated to first {max_rows_per_sheet} records (total {len(parsed)}).")
        else:
            sections.append(
                ExtractedSection(
                    section_order=0,
                    section_type="record",
                    heading="Root Value",
                    content_text=json.dumps(parsed, ensure_ascii=False),
                    structured_json={"value": parsed},
                )
            )

        return ExtractionResult(self.file_format, sections, metadata, warnings)


class ExtractorRegistry:
    """Extensible mapping from normalized file format to DocumentExtractor."""

    def __init__(self) -> None:
        self._extractors: dict[str, DocumentExtractor] = {}

    def register(self, extractor: DocumentExtractor) -> None:
        self._extractors[extractor.file_format.lower()] = extractor

    def get(self, file_format: str) -> DocumentExtractor:
        extractor = self._extractors.get(file_format.lower())
        if extractor is None:
            raise DocumentExtractionError(
                f"No extraction adapter registered for format '{file_format}'.",
                code="UNSUPPORTED_FORMAT",
            )
        return extractor


def build_default_extractor_registry() -> ExtractorRegistry:
    registry = ExtractorRegistry()
    for extractor in (
        PdfExtractor(),
        DocxExtractor(),
        TxtExtractor(),
        CsvExtractor(),
        XlsxExtractor(),
        XlsExtractor(),
        JsonExtractor(),
    ):
        registry.register(extractor)
    return registry
