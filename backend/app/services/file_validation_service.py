from collections.abc import Callable
import csv
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

_SAFE_SCOPE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class FileValidationError(ValueError):
    """Raised when an uploaded file fails extension, size, or content validation."""

    def __init__(self, message: str, *, code: str = "INVALID_FILE") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class FormatSpec:
    """Extensible definition for a supported ingestion file format."""

    format_name: str
    extensions: tuple[str, ...]
    canonical_mime: str
    validator: Callable[[bytes], dict[str, object]]


@dataclass(frozen=True)
class ValidatedFile:
    """Verified metadata produced by FileValidationService."""

    original_filename: str
    extension: str
    file_format: str
    detected_mime_type: str
    size_bytes: int
    checksum_sha256: str
    validation_metadata: dict[str, object]


def _validate_pdf(content: bytes) -> dict[str, object]:
    if not content.startswith(b"%PDF-"):
        raise FileValidationError(
            "File does not contain a valid PDF header.",
            code="INVALID_FILE_CONTENT",
        )
    header_line = content[:16].decode("latin-1", errors="ignore").strip()
    return {"pdf_header": header_line}


def _validate_zip_office(content: bytes, required_entry: str, label: str) -> dict[str, object]:
    if not content.startswith(b"PK\x03\x04"):
        raise FileValidationError(
            f"File is not a valid {label} archive.",
            code="INVALID_FILE_CONTENT",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            if required_entry not in names:
                raise FileValidationError(
                    f"File is missing required {label} structure ({required_entry}).",
                    code="INVALID_FILE_CONTENT",
                )
            return {"archive_entries": len(names)}
    except zipfile.BadZipFile as exc:
        raise FileValidationError(
            f"Corrupted {label} archive.",
            code="INVALID_FILE_CONTENT",
        ) from exc


def _validate_docx(content: bytes) -> dict[str, object]:
    return _validate_zip_office(content, "word/document.xml", "DOCX")


def _validate_xlsx(content: bytes) -> dict[str, object]:
    return _validate_zip_office(content, "xl/workbook.xml", "XLSX")


def _validate_xls(content: bytes) -> dict[str, object]:
    if not content.startswith(_OLE2_MAGIC):
        raise FileValidationError(
            "File does not contain a valid legacy Excel (.xls) OLE2 signature.",
            code="INVALID_FILE_CONTENT",
        )
    return {"container": "ole2"}


def _validate_txt(content: bytes) -> dict[str, object]:
    if b"\x00" in content:
        raise FileValidationError(
            "Plain text file contains binary null bytes.",
            code="INVALID_FILE_CONTENT",
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileValidationError(
            "Plain text file must be valid UTF-8.",
            code="INVALID_FILE_CONTENT",
        ) from exc
    return {"line_count": len(text.splitlines())}


def _validate_csv(content: bytes) -> dict[str, object]:
    if b"\x00" in content:
        raise FileValidationError(
            "CSV file contains binary null bytes.",
            code="INVALID_FILE_CONTENT",
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileValidationError(
            "CSV file must be valid UTF-8.",
            code="INVALID_FILE_CONTENT",
        ) from exc
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        raise FileValidationError(
            "CSV file could not be parsed safely.",
            code="INVALID_FILE_CONTENT",
        ) from exc
    if not rows:
        raise FileValidationError(
            "CSV file contains no rows.",
            code="INVALID_FILE_CONTENT",
        )
    return {
        "row_count": len(rows),
        "column_count": len(rows[0]) if rows else 0,
    }


def _validate_json(content: bytes) -> dict[str, object]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileValidationError(
            "JSON file must be valid UTF-8.",
            code="INVALID_FILE_CONTENT",
        ) from exc
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FileValidationError(
            f"Invalid JSON content: {exc.msg}.",
            code="INVALID_FILE_CONTENT",
        ) from exc
    return {"json_root_type": type(parsed).__name__}


class FormatValidatorRegistry:
    """Registry allowing new ingestion formats to be plugged in without rewriting core logic."""

    def __init__(self) -> None:
        self._by_extension: dict[str, FormatSpec] = {}
        self._formats: dict[str, FormatSpec] = {}

    def register(self, spec: FormatSpec) -> None:
        self._formats[spec.format_name] = spec
        for ext in spec.extensions:
            normalized = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
            self._by_extension[normalized] = spec

    def get_by_extension(self, extension: str) -> FormatSpec | None:
        return self._by_extension.get(extension.lower())

    @property
    def supported_extensions(self) -> list[str]:
        return sorted(self._by_extension.keys())

    @property
    def supported_formats(self) -> list[str]:
        return sorted(self._formats.keys())


def build_default_format_registry() -> FormatValidatorRegistry:
    registry = FormatValidatorRegistry()
    registry.register(
        FormatSpec("pdf", (".pdf",), "application/pdf", _validate_pdf)
    )
    registry.register(
        FormatSpec(
            "docx",
            (".docx",),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            _validate_docx,
        )
    )
    registry.register(
        FormatSpec("txt", (".txt",), "text/plain", _validate_txt)
    )
    registry.register(
        FormatSpec("csv", (".csv",), "text/csv", _validate_csv)
    )
    registry.register(
        FormatSpec(
            "xlsx",
            (".xlsx",),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            _validate_xlsx,
        )
    )
    registry.register(
        FormatSpec("xls", (".xls",), "application/vnd.ms-excel", _validate_xls)
    )
    registry.register(
        FormatSpec("json", (".json",), "application/json", _validate_json)
    )
    return registry


def validate_scope_identifier(value: str, label: str) -> str:
    """Validate owner_id and workspace_id against traversal or unsafe characters."""
    cleaned = (value or "").strip()
    if not _SAFE_SCOPE_RE.match(cleaned):
        raise FileValidationError(
            f"Invalid {label}. Must match alphanumeric, '.', '_', or '-' characters.",
            code="INVALID_SCOPE",
        )
    return cleaned


class FileValidationService:
    """Validates filenames, extensions, sizes, and actual content for uploaded files."""

    def __init__(
        self,
        *,
        max_upload_size_bytes: int,
        registry: FormatValidatorRegistry | None = None,
    ) -> None:
        self._max_upload_size_bytes = max_upload_size_bytes
        self._registry = registry or build_default_format_registry()

    @property
    def max_upload_size_bytes(self) -> int:
        return self._max_upload_size_bytes

    @property
    def supported_formats(self) -> list[str]:
        return self._registry.supported_formats

    @property
    def supported_extensions(self) -> list[str]:
        return self._registry.supported_extensions

    def sanitize_filename(self, raw_filename: str | None) -> str:
        if not raw_filename or "\x00" in raw_filename:
            raise FileValidationError("Filename is required and must be valid.", code="INVALID_FILENAME")
        # Normalize Windows and POSIX separators, then extract base name only
        base = Path(raw_filename.replace("\\", "/")).name.strip()
        if not base or base in {".", ".."}:
            raise FileValidationError("Invalid filename.", code="INVALID_FILENAME")
        if len(base) > 512:
            raise FileValidationError("Filename exceeds maximum length.", code="INVALID_FILENAME")
        return base

    def validate(self, *, filename: str | None, content: bytes) -> ValidatedFile:
        safe_name = self.sanitize_filename(filename)
        ext = Path(safe_name).suffix.lower()
        spec = self._registry.get_by_extension(ext)
        if spec is None:
            allowed = ", ".join(self._registry.supported_extensions)
            raise FileValidationError(
                f"Unsupported file format '{ext or '(none)'}'. Supported: {allowed}.",
                code="UNSUPPORTED_FORMAT",
            )

        size_bytes = len(content)
        if size_bytes == 0:
            raise FileValidationError("Uploaded file is empty.", code="EMPTY_FILE")
        if size_bytes > self._max_upload_size_bytes:
            raise FileValidationError(
                f"File size ({size_bytes} bytes) exceeds maximum limit ({self._max_upload_size_bytes} bytes).",
                code="FILE_TOO_LARGE",
            )

        format_meta = spec.validator(content)
        checksum = hashlib.sha256(content).hexdigest()
        return ValidatedFile(
            original_filename=safe_name,
            extension=ext,
            file_format=spec.format_name,
            detected_mime_type=spec.canonical_mime,
            size_bytes=size_bytes,
            checksum_sha256=checksum,
            validation_metadata=format_meta,
        )
