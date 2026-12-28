from pathlib import Path

from app.services.multimodal.models import (
    DetectedMedia,
    MediaType,
    SUPPORTED_AUDIO_EXTS,
    SUPPORTED_DOCUMENT_EXTS,
    SUPPORTED_IMAGE_EXTS,
    SUPPORTED_VIDEO_EXTS,
)


def _ext_of(filename: str) -> str:
    return Path(filename or "").suffix.lstrip(".").lower()


def detect_signature(header: bytes) -> tuple[MediaType, str] | None:
    """Detect actual media type & format strictly from leading file magic bytes."""
    if not header:
        return None
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return MediaType.IMAGE, "png"
    if header.startswith(b"\xff\xd8\xff"):
        return MediaType.IMAGE, "jpeg"
    if header.startswith(b"BM"):
        return MediaType.IMAGE, "bmp"
    if header.startswith((b"II*\x00", b"MM\x00*")):
        return MediaType.IMAGE, "tiff"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return MediaType.IMAGE, "webp"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return MediaType.AUDIO, "wav"
    if header.startswith(b"fLaC"):
        return MediaType.AUDIO, "flac"
    if header.startswith(b"OggS"):
        return MediaType.AUDIO, "ogg"
    if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return MediaType.AUDIO, "mp3"
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand.startswith(b"M4A"):
            return MediaType.AUDIO, "m4a"
        if brand.startswith(b"qt"):
            return MediaType.VIDEO, "mov"
        return MediaType.VIDEO, "mp4"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return MediaType.VIDEO, "mkv"
    if header.startswith(b"%PDF-"):
        return MediaType.DOCUMENT, "pdf"
    if header.startswith(b"PK\x03\x04"):
        return MediaType.DOCUMENT, "zip_office"
    return None


def detect_and_validate_media(filename: str, header: bytes) -> DetectedMedia:
    """Validate file extension against binary signature without trusting client MIME types."""
    ext = _ext_of(filename)
    sig = detect_signature(header)

    if ext in SUPPORTED_IMAGE_EXTS:
        expected_norm = "jpeg" if ext in {"jpg", "jpeg"} else ("tiff" if ext in {"tif", "tiff"} else ext)
        if sig is None:
            return DetectedMedia(MediaType.IMAGE, "unknown", ext, False, False, "Missing or invalid image signature.")
        if sig[0] != MediaType.IMAGE or sig[1] != expected_norm:
            return DetectedMedia(
                MediaType.IMAGE,
                sig[1],
                ext,
                False,
                False,
                f"Extension '.{ext}' does not match detected image signature '{sig[1]}'.",
            )
        return DetectedMedia(MediaType.IMAGE, sig[1], ext, True, True)

    if ext in SUPPORTED_AUDIO_EXTS:
        if sig is None:
            return DetectedMedia(MediaType.AUDIO, "unknown", ext, False, False, "Missing or invalid audio signature.")
        if sig[0] != MediaType.AUDIO:
            return DetectedMedia(
                MediaType.AUDIO,
                sig[1],
                ext,
                False,
                False,
                f"Extension '.{ext}' does not match detected audio signature '{sig[1]}'.",
            )
        return DetectedMedia(MediaType.AUDIO, sig[1], ext, True, True)

    if ext in SUPPORTED_VIDEO_EXTS:
        if sig is None:
            return DetectedMedia(MediaType.VIDEO, "unknown", ext, False, False, "Missing or invalid video signature.")
        if sig[0] != MediaType.VIDEO:
            return DetectedMedia(
                MediaType.VIDEO,
                sig[1],
                ext,
                False,
                False,
                f"Extension '.{ext}' does not match detected video signature '{sig[1]}'.",
            )
        return DetectedMedia(MediaType.VIDEO, sig[1], ext, True, True)

    if ext in SUPPORTED_DOCUMENT_EXTS:
        return DetectedMedia(MediaType.DOCUMENT, ext, ext, sig is not None, True)

    return DetectedMedia(
        MediaType.UNKNOWN,
        sig[1] if sig else "unknown",
        ext,
        False,
        False,
        f"Unsupported media extension '.{ext}'.",
    )
