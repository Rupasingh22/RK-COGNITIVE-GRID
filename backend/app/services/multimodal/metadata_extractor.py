import hashlib
import io
import struct
from typing import Any
import wave


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_image_metadata(data: bytes, *, max_pixels: int = 40_000_000) -> dict[str, Any]:
    """Extract real image dimensions & format safely from headers (no Pillow required)."""
    meta: dict[str, Any] = {"size_bytes": len(data), "sha256": sha256_hex(data)}
    width: int | None = None
    height: int | None = None
    fmt = "unknown"

    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        fmt = "png"
        width, height = struct.unpack(">II", data[16:24])
    elif data.startswith(b"BM") and len(data) >= 26:
        fmt = "bmp"
        width, height = struct.unpack("<ii", data[18:26])
        height = abs(height)
    elif data.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg"
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[i + 5 : i + 9])
                break
            if marker in (0xD8, 0xD9):
                i += 2
                continue
            seg_len = struct.unpack(">H", data[i + 2 : i + 4])[0]
            i += 2 + max(2, seg_len)
    elif len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        fmt = "webp"
    elif data.startswith((b"II*\x00", b"MM\x00*")):
        fmt = "tiff"

    meta["format"] = fmt
    meta["width"] = width
    meta["height"] = height
    if width and height:
        pixels = int(width) * int(height)
        meta["pixel_count"] = pixels
        meta["decompression_bomb_risk"] = pixels > max_pixels
    else:
        meta["decompression_bomb_risk"] = False
    return meta


def extract_audio_metadata(data: bytes, fmt: str) -> dict[str, Any]:
    """Extract real audio metadata (full WAV header via stdlib wave; signature metadata for others)."""
    meta: dict[str, Any] = {
        "format": fmt,
        "size_bytes": len(data),
        "sha256": sha256_hex(data),
    }
    if fmt == "wav":
        try:
            with wave.open(io.BytesIO(data), "rb") as wf:
                channels = wf.getnchannels()
                sample_rate = wf.getframerate()
                sample_width = wf.getsampwidth()
                n_frames = wf.getnframes()
                duration_ms = int((n_frames / sample_rate) * 1000) if sample_rate > 0 else 0
                meta.update(
                    {
                        "channels": channels,
                        "sample_rate_hz": sample_rate,
                        "bit_depth": sample_width * 8,
                        "frame_count": n_frames,
                        "duration_ms": duration_ms,
                    }
                )
        except Exception as exc:
            meta["parse_warning"] = f"WAV header parse error: {type(exc).__name__}"
    return meta


def extract_video_metadata(data: bytes, fmt: str) -> dict[str, Any]:
    """Extract safe container-level metadata without assuming FFmpeg is installed."""
    meta: dict[str, Any] = {
        "format": fmt,
        "size_bytes": len(data),
        "sha256": sha256_hex(data),
    }
    if len(data) >= 12 and data[4:8] == b"ftyp":
        meta["container_brand"] = data[8:12].decode("ascii", errors="ignore").strip()
    return meta
