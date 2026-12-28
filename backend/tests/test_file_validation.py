import io
import zipfile

import pytest

from app.services.file_validation_service import (
    FileValidationError,
    FileValidationService,
    validate_scope_identifier,
)


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_supported_formats_validate_successfully() -> None:
    svc = FileValidationService(max_upload_size_bytes=1024 * 1024)

    pdf = svc.validate(filename="report.pdf", content=b"%PDF-1.7\n%sample")
    assert pdf.file_format == "pdf"
    assert pdf.detected_mime_type == "application/pdf"

    docx = svc.validate(
        filename="memo.docx",
        content=_make_zip_bytes({"word/document.xml": b"<document/>"}),
    )
    assert docx.file_format == "docx"

    txt = svc.validate(filename="notes.txt", content=b"Hello world\nLine 2")
    assert txt.file_format == "txt"
    assert txt.validation_metadata["line_count"] == 2

    csv_file = svc.validate(filename="data.csv", content=b"id,name\n1,Alice\n2,Bob")
    assert csv_file.file_format == "csv"
    assert csv_file.validation_metadata["row_count"] == 3

    xlsx = svc.validate(
        filename="sheet.xlsx",
        content=_make_zip_bytes({"xl/workbook.xml": b"<workbook/>"}),
    )
    assert xlsx.file_format == "xlsx"

    xls = svc.validate(
        filename="legacy.xls",
        content=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 16,
    )
    assert xls.file_format == "xls"

    js = svc.validate(filename="payload.json", content=b'{"ok": true, "items": [1, 2]}')
    assert js.file_format == "json"
    assert js.validation_metadata["json_root_type"] == "dict"


@pytest.mark.parametrize("filename", ["malware.exe", "script.sh", "README", "archive.zip"])
def test_unsupported_extensions_rejected(filename: str) -> None:
    svc = FileValidationService(max_upload_size_bytes=1024 * 1024)
    with pytest.raises(FileValidationError) as exc_info:
        svc.validate(filename=filename, content=b"hello")
    assert exc_info.value.code == "UNSUPPORTED_FORMAT"


def test_invalid_file_contents_rejected() -> None:
    svc = FileValidationService(max_upload_size_bytes=1024 * 1024)

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="fake.pdf", content=b"not a pdf")
    assert exc.value.code == "INVALID_FILE_CONTENT"

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="fake.docx", content=_make_zip_bytes({"other.txt": b"x"}))
    assert exc.value.code == "INVALID_FILE_CONTENT"

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="fake.xlsx", content=b"not a zip")
    assert exc.value.code == "INVALID_FILE_CONTENT"

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="fake.xls", content=b"not ole2")
    assert exc.value.code == "INVALID_FILE_CONTENT"

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="bad.json", content=b"{invalid json")
    assert exc.value.code == "INVALID_FILE_CONTENT"

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="bin.txt", content=b"hello\x00world")
    assert exc.value.code == "INVALID_FILE_CONTENT"


def test_file_size_limits_enforced() -> None:
    svc = FileValidationService(max_upload_size_bytes=10)

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="empty.txt", content=b"")
    assert exc.value.code == "EMPTY_FILE"

    with pytest.raises(FileValidationError) as exc:
        svc.validate(filename="large.txt", content=b"x" * 11)
    assert exc.value.code == "FILE_TOO_LARGE"


def test_filename_sanitization_and_scope_validation() -> None:
    svc = FileValidationService(max_upload_size_bytes=1024)
    validated = svc.validate(filename="../../secret/notes.txt", content=b"safe")
    assert validated.original_filename == "notes.txt"

    win_validated = svc.validate(filename=r"C:\temp\subdir\notes.txt", content=b"safe")
    assert win_validated.original_filename == "notes.txt"

    assert validate_scope_identifier("ws_alpha-1", "workspace_id") == "ws_alpha-1"
    with pytest.raises(FileValidationError):
        validate_scope_identifier("../escape", "workspace_id")
