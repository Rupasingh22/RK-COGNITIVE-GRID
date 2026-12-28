import io

from docx import Document as DocxDocument
import openpyxl
import pytest

from app.services.extraction import (
    DocumentExtractionError,
    ExtractedSection,
    SemanticChunker,
    build_default_extractor_registry,
)
from app.services.extraction.normalizer import detect_language_hint, normalize_text


def _make_blank_pdf_bytes() -> bytes:
    # Minimal valid 1-page PDF with no extractable text (simulates scanned/image-only PDF)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >> endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
        b"0000000058 00000 n \n0000000115 00000 n \n"
        b"trailer << /Size 4 /Root 1 0 R >>\nstartxref\n190\n%%EOF\n"
    )


def _make_text_pdf_bytes(text: str) -> bytes:
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 20 150 Td ({safe_text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(body))
        body.extend(obj)
    xref_pos = len(body)
    body.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        body.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    body.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(body)


def _make_docx_bytes() -> bytes:
    doc = DocxDocument()
    doc.core_properties.title = "Architecture Overview"
    doc.core_properties.author = "Engineering Team"
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("This is the introduction paragraph for RK-COGNITIVE-GRID.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Phase"
    table.cell(0, 1).text = "Status"
    table.cell(1, 0).text = "Phase 5"
    table.cell(1, 1).text = "Active"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Metrics"
    ws.append(["Service", "Status"])
    ws.append(["PostgreSQL", "ready"])
    ws.append(["Neo4j", "ready"])
    wb.create_sheet("EmptySheet")
    wb.properties.title = "Platform Report"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_pdf_text_and_scanned_detection() -> None:
    registry = build_default_extractor_registry()
    pdf_ext = registry.get("pdf")

    res = pdf_ext.extract(
        _make_text_pdf_bytes("Hello Cognitive Grid PDF extraction test with sufficient body text."),
        filename="sample.pdf",
    )
    assert res.metadata.page_count == 1
    assert res.metadata.ocr_required is False
    assert len(res.sections) == 1
    assert res.sections[0].page_number == 1
    assert "Hello Cognitive Grid PDF extraction test" in res.sections[0].content_text

    blank = pdf_ext.extract(_make_blank_pdf_bytes(), filename="scanned.pdf")
    assert blank.metadata.page_count == 1
    assert blank.metadata.ocr_required is True
    assert any("OCR" in w for w in blank.warnings)


def test_docx_structure_table_and_metadata() -> None:
    ext = build_default_extractor_registry().get("docx")
    res = ext.extract(_make_docx_bytes(), filename="arch.docx")
    assert res.metadata.title == "Architecture Overview"
    assert res.metadata.author == "Engineering Team"
    assert res.metadata.table_count == 1
    types = [s.section_type for s in res.sections]
    assert types == ["heading", "paragraph", "table"]
    assert res.sections[2].structured_json is not None
    assert res.sections[2].structured_json["headers"] == ["Phase", "Status"]


def test_txt_csv_xlsx_json_extractors() -> None:
    registry = build_default_extractor_registry()

    txt_res = registry.get("txt").extract(
        b"First paragraph.\r\n\r\n\r\n- item one\r\n- item two\x07",
        filename="notes.txt",
    )
    assert len(txt_res.sections) == 2
    assert txt_res.sections[0].section_type == "paragraph"
    assert txt_res.sections[1].section_type == "list"
    assert "\x07" not in txt_res.sections[1].content_text

    csv_res = registry.get("csv").extract(
        b"id,name\n1,Alice\n2,Bob,ExtraCol\n",
        filename="users.csv",
    )
    assert csv_res.metadata.table_count == 1
    assert csv_res.sections[0].row_start == 2
    assert any("expected 2" in w for w in csv_res.warnings)

    xlsx_res = registry.get("xlsx").extract(_make_xlsx_bytes(), filename="metrics.xlsx")
    assert xlsx_res.metadata.sheet_count == 2
    assert xlsx_res.metadata.table_count == 1
    assert xlsx_res.sections[0].sheet_name == "Metrics"
    assert any("EmptySheet" in w for w in xlsx_res.warnings)

    json_res = registry.get("json").extract(
        b'{"platform": "RK", "nested": {"phase": 5}}',
        filename="meta.json",
    )
    assert len(json_res.sections) == 2
    assert json_res.sections[0].section_type == "record"

    with pytest.raises(DocumentExtractionError):
        registry.get("xls").extract(b"not an xls file", filename="bad.xls")

    with pytest.raises(DocumentExtractionError):
        registry.get("json").extract(b"{broken", filename="bad.json")


def test_normalizer_and_semantic_chunker_provenance() -> None:
    assert normalize_text("a\x00\x07  b\r\n\r\n\r\nc") == "a b\n\nc"
    assert detect_language_hint("This is the document and that is in the system for the platform with the data by the team on the grid.") == "en"

    chunker = SemanticChunker(chunk_size=220, chunk_overlap=30, min_chunk_size=40)
    sections = [
        ("sec_1", ExtractedSection(0, "heading", "Section A", heading="Section A", level=1, page_number=1)),
        ("sec_2", ExtractedSection(1, "paragraph", "Word " * 70, heading="Section A", page_number=1)),
        ("sec_3", ExtractedSection(2, "table", "A | B\n--- | ---\n1 | 2", heading="Table 1", page_number=2, row_start=1, row_end=2)),
    ]
    c1 = chunker.chunk(document_id="doc_1", filename="f.docx", file_format="docx", sections=sections)
    c2 = chunker.chunk(document_id="doc_1", filename="f.docx", file_format="docx", sections=sections)

    assert len(c1) >= 2
    assert [c.id for c in c1] == [c.id for c in c2]  # deterministic IDs
    assert c1[-1].chunk_type == "table"
    assert c1[-1].page_number == 2
    assert c1[-1].provenance["document_id"] == "doc_1"
    assert c1[-1].provenance["section_ids"] == ["sec_3"]
